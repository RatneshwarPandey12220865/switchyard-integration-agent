"""Moves a run forward: starts it, resumes it after decisions, or picks it up after a crash."""

import logging
from contextlib import asynccontextmanager
from datetime import timedelta

from langgraph.types import Command
from mcp import Client
from sqlalchemy import and_, or_, select, update

from app.agent.graph import RunCancelled, build_graph
from app.agent.planner import PlannerUnavailable, get_planner
from app.config import get_settings
from app.db import session
from app.models import Run, now
from app.tools import build_server

log = logging.getLogger(__name__)
LEASE = timedelta(minutes=5)


@asynccontextmanager
async def checkpointer():
    url = get_settings().database_url
    if url.startswith("sqlite"):
        from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

        path = url.split("///", 1)[1].replace(".db", "-checkpoints.db")
        async with AsyncSqliteSaver.from_conn_string(path) as saver:
            yield saver
    else:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        plain = url.replace("postgresql+asyncpg://", "postgresql://")
        async with AsyncPostgresSaver.from_conn_string(plain) as saver:
            yield saver


async def prepare_checkpoints() -> None:
    async with checkpointer() as saver:
        await saver.setup()


def _stalled():
    return and_(Run.status == "running", Run.leased_at < now() - LEASE)


async def unfinished_runs() -> list[str]:
    """Runs that were waiting for a worker, or whose worker has gone quiet."""
    async with session() as db:
        query = select(Run.id).where(or_(Run.status == "queued", _stalled()))
        return list(await db.scalars(query))


async def _claim(run_id: str) -> Run | None:
    async with session() as db:
        claimed = await db.execute(
            update(Run)
            .where(Run.id == run_id, or_(Run.status == "queued", _stalled()))
            .values(status="running", leased_at=now())
        )
        await db.commit()
        return await db.get(Run, run_id) if claimed.rowcount else None


async def _finish(run_id: str, status: str, **values) -> None:
    if status != "waiting":
        values["finished_at"] = now()
    async with session() as db:
        # A cancellation that arrived in the meantime wins.
        await db.execute(
            update(Run)
            .where(Run.id == run_id, Run.status == "running")
            .values(status=status, **values)
        )
        await db.commit()


async def _drive(run: Run):
    """Run the graph until it ends or waits, and return its state."""
    config = {"configurable": {"thread_id": run.id}, "recursion_limit": 100}
    problem = None
    async with checkpointer() as saver, Client(build_server()) as mcp:
        # The client wraps whatever leaves this block in an ExceptionGroup, so errors that need
        # their own handling are carried out by hand.
        try:
            graph = build_graph(run.id, get_planner(), mcp, saver)
            saved = await graph.aget_state(config)
            if not saved.next:
                first = [{"role": "user", "content": run.question}]
                move = {"messages": first, "requests": [], "turns": 0, "answer": ""}
            elif saved.interrupts:
                move = Command(resume=True)
            else:
                move = None  # continue from the node that did not finish
            await graph.ainvoke(move, config)
            return await graph.aget_state(config)
        except (RunCancelled, PlannerUnavailable) as error:
            problem = error
    raise problem


async def advance(run_id: str) -> None:
    run = await _claim(run_id)
    if run is None:
        return
    try:
        state = await _drive(run)
        if state.next:
            await _finish(run.id, "waiting")
        else:
            await _finish(run.id, "succeeded", answer=state.values["answer"], error=None)
    except RunCancelled:
        log.info("Run %s was cancelled", run.id)
    except PlannerUnavailable as error:
        await _finish(run.id, "failed", error=str(error))
    except Exception:
        log.exception("Run %s stopped unexpectedly", run.id)
        await _finish(run.id, "failed", error="Unexpected error. The server log has the details")
