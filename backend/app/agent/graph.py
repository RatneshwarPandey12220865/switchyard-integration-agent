"""The agent as a LangGraph graph.

    think -> look -> propose -> act -> think ... -> answer

`think` asks the planner what to do. `look` runs read tools at once and in parallel. `propose` saves
the writes and interrupts until a person has decided on each one. `act` runs the approved writes.
Proposing and acting are separate nodes because LangGraph repeats an interrupted node from its
start, and nothing with an outside effect may be repeated that way.
"""

import asyncio
import json
from typing import TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from mcp import Client
from sqlalchemy import func, select, update

from app.agent.planner import Planner
from app.config import get_settings
from app.db import session
from app.models import Run, ToolCall, now
from app.tools import CALL_META, SYSTEM


class RunCancelled(RuntimeError):
    pass


class RunState(TypedDict, total=False):
    messages: list[dict]
    requests: list[dict]  # tool calls of the current turn, in the model's order
    turns: int
    answer: str


async def _heartbeat(run_id: str) -> None:
    async with session() as db:
        alive = await db.execute(
            update(Run).where(Run.id == run_id, Run.status == "running").values(leased_at=now())
        )
        await db.commit()
    if not alive.rowcount:
        raise RunCancelled


async def _open_call(run_id: str, request: dict, writes: bool) -> ToolCall:
    """Find the row for this tool call or create it. Safe to call again after a restart."""
    async with session() as db:
        row = await db.scalar(
            select(ToolCall).where(ToolCall.run_id == run_id, ToolCall.call_id == request["id"])
        )
        if row is None:
            count = await db.scalar(
                select(func.count(ToolCall.id)).where(ToolCall.run_id == run_id)
            )
            row = ToolCall(
                run_id=run_id,
                call_id=request["id"],
                position=count + 1,
                tool=request["name"],
                system=SYSTEM[request["name"]],
                writes=writes,
                arguments=request["arguments"],
                status="proposed" if writes else "running",
            )
            db.add(row)
            await db.commit()
        return row


async def _run_tool(mcp: Client, row: ToolCall) -> None:
    if row.status in ("done", "failed"):
        return
    result = await mcp.call_tool(row.tool, row.arguments, meta={CALL_META: row.id})
    text = " ".join(part.text for part in result.content if part.type == "text")
    async with session() as db:
        saved = await db.get(ToolCall, row.id)
        saved.finished_at = now()
        if result.is_error:
            saved.status = "failed"
            saved.error = text.removeprefix(f"Error executing tool {row.tool}: ")
        else:
            saved.status, saved.result = "done", result.structured_content
        await db.commit()


def _tool_result(row: ToolCall) -> dict:
    block = {"type": "tool_result", "tool_use_id": row.call_id}
    if row.status == "done":
        content = row.result or {}
        if row.edited:  # tell the model what really went out
            content = {**content, "changed_by_a_person_to": row.arguments}
        return {**block, "content": json.dumps(content, sort_keys=True)}
    if row.status == "rejected":
        reason = f" Reason: {row.note}" if row.note else ""
        return {**block, "is_error": True, "content": f"A person declined this action.{reason}"}
    return {**block, "is_error": True, "content": row.error or "The tool did not finish"}


def build_graph(run_id: str, planner: Planner, mcp: Client, checkpointer: BaseCheckpointSaver):
    async def catalogue() -> tuple[list, set[str]]:
        tools = (await mcp.list_tools()).tools
        reads = {t.name for t in tools if t.annotations and t.annotations.read_only_hint}
        return tools, reads

    async def think(state: RunState) -> RunState:
        await _heartbeat(run_id)
        if state["turns"] >= get_settings().max_turns:
            return {
                "answer": "I stopped, because this took more steps than allowed.",
                "requests": [],
            }
        tools, _ = await catalogue()
        turn = await planner.next(state["messages"], tools)
        async with session() as db:
            await db.execute(
                update(Run)
                .where(Run.id == run_id)
                .values(
                    model=turn.model,
                    input_tokens=Run.input_tokens + turn.input_tokens,
                    output_tokens=Run.output_tokens + turn.output_tokens,
                    cost_usd=Run.cost_usd + turn.cost_usd,
                )
            )
            await db.commit()
        return {
            "messages": [*state["messages"], {"role": "assistant", "content": turn.content}],
            "requests": [
                {"id": r.id, "name": r.name, "arguments": r.arguments} for r in turn.requests
            ],
            "turns": state["turns"] + 1,
            "answer": turn.text,
        }

    async def split(state: RunState) -> tuple[list[dict], list[dict]]:
        _, reads = await catalogue()
        known = [r for r in state["requests"] if r["name"] in SYSTEM]
        # Anything not marked read-only counts as a write.
        return (
            [r for r in known if r["name"] in reads],
            [r for r in known if r["name"] not in reads],
        )

    async def look(state: RunState) -> RunState:
        await _heartbeat(run_id)
        reads, _ = await split(state)
        rows = [await _open_call(run_id, request, writes=False) for request in reads]
        await asyncio.gather(*(_run_tool(mcp, row) for row in rows))
        return {}

    async def propose(state: RunState) -> RunState:
        _, writes = await split(state)
        rows = [await _open_call(run_id, request, writes=True) for request in writes]
        # The decisions live in the database. A resume without them waits again.
        while waiting := [row.id for row in rows if row.status == "proposed"]:
            interrupt({"tool_calls": waiting})
        return {}

    async def act(state: RunState) -> RunState:
        await _heartbeat(run_id)
        async with session() as db:
            approved = (
                await db.scalars(
                    select(ToolCall)
                    .where(ToolCall.run_id == run_id, ToolCall.status == "approved")
                    .order_by(ToolCall.position)
                )
            ).all()
        for row in approved:  # one at a time, in the order they were shown
            await _run_tool(mcp, row)
        async with session() as db:
            rows = {
                row.call_id: row
                for row in await db.scalars(select(ToolCall).where(ToolCall.run_id == run_id))
            }
        # Every call of the turn gets its result, all in one message.
        results = [
            _tool_result(rows[request["id"]])
            if request["id"] in rows
            else {
                "type": "tool_result",
                "tool_use_id": request["id"],
                "is_error": True,
                "content": f"There is no tool called {request['name']}",
            }
            for request in state["requests"]
        ]
        return {"messages": [*state["messages"], {"role": "user", "content": results}]}

    graph = StateGraph(RunState)
    for node in (think, look, propose, act):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "think")
    graph.add_conditional_edges("think", lambda s: "look" if s["requests"] else END, ["look", END])
    graph.add_edge("look", "propose")
    graph.add_edge("propose", "act")
    graph.add_edge("act", "think")
    return graph.compile(checkpointer=checkpointer)
