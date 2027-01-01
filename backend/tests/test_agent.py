import itertools
from datetime import timedelta
from types import SimpleNamespace

import fakeredis
import pytest
from redis.exceptions import TimeoutError as RedisTimeoutError
from sqlalchemy import select, update

from app import queue, services
from app.agent import graph, planner, runner
from app.agent.planner import ToolRequest, Turn
from app.db import session
from app.models import Run, ToolCall, now
from app.schemas import Decision


class ProcessDied(BaseException):
    """Not an Exception, so nothing in the application gets to handle it."""


NOTIFY = "Find customers whose orders are delayed and notify the account manager"


@pytest.fixture(autouse=True)
async def checkpoints(database):
    await runner.prepare_checkpoints()


async def ask(question):
    async with session() as db:
        run = await services.start_run(db, question, "leela@northline.example")
    await queue.settle()
    return run.id


async def look(run_id):
    async with session() as db:
        calls = select(ToolCall).where(ToolCall.run_id == run_id).order_by(ToolCall.position)
        return await db.get(Run, run_id), list(await db.scalars(calls))


async def decide(run_id, choose=lambda call: {"approve": True}):
    _, calls = await look(run_id)
    decisions = [
        Decision(tool_call_id=call.id, **choose(call))
        for call in calls
        if call.status == "proposed"
    ]
    async with session() as db:
        await services.decide(db, run_id, decisions, "marcus@northline.example")
    await queue.settle()


async def test_question_from_the_brief_end_to_end(connected):
    run_id = await ask(NOTIFY)
    run, calls = await look(run_id)
    assert run.status == "waiting"
    assert connected.mails == []
    recipients = {c.arguments["to"] for c in calls if c.tool == "send_email"}
    assert len(recipients) == 3  # one email per account manager

    await decide(run_id)
    run, calls = await look(run_id)
    assert run.status == "succeeded", run.error
    assert {c.status for c in calls} == {"done"}
    assert {mail["to"] for mail in connected.mails} == recipients
    noted = [account["name"] for account in connected.accounts if account["notes"]]
    assert noted == [
        "Bluepeak Outdoors",
        "Marigold Stores",
        "Tidewater Hotels",
        "Pinecrest Schools",
    ]
    # A similar name is not proof, so nobody was told about these two.
    assert "Northgate Logistics and Iron Bark Cycle Works" in run.answer
    assert not any("Ironbark" in mail["body"] for mail in connected.mails)


async def test_declined_and_edited_actions(connected):
    run_id = await ask(NOTIFY)

    def choose(call):
        if call.arguments.get("to") == "sofia.lindqvist@northline.example":
            return {"approve": True, "arguments": {**call.arguments, "subject": "Please read"}}
        return {"approve": False, "note": "Already told"}

    await decide(run_id, choose)
    run, calls = await look(run_id)
    assert run.status == "succeeded"
    assert [mail["subject"] for mail in connected.mails] == ["Please read"]
    assert "Already told" in run.answer
    assert [call.edited for call in calls if call.status == "done" and call.writes] == [True]


async def test_partial_decisions_keep_the_run_waiting(connected):
    run_id = await ask(NOTIFY)
    _, calls = await look(run_id)
    first = next(call for call in calls if call.status == "proposed")
    async with session() as db:
        choice = [Decision(tool_call_id=first.id, approve=True)]
        await services.decide(db, run_id, choice, "marcus@northline.example")
    await queue.settle()
    assert (await look(run_id))[0].status == "waiting"
    assert connected.mails == []


async def test_missing_connection_is_reported_not_hidden(sandbox):
    run_id = await ask(NOTIFY)
    await decide(run_id)
    run, _ = await look(run_id)
    assert run.status == "succeeded"
    assert "Mail is not connected" in run.answer


async def test_outage_ends_with_an_explanation(sandbox):
    sandbox.modes["erp"] = "down"
    run, calls = await look(await ask(NOTIFY))
    assert run.status == "succeeded"
    assert run.answer.startswith("I had to stop. ERP")
    assert calls[0].status == "failed"


async def test_crash_after_sending_does_not_send_twice(connected, monkeypatch):
    run_id = await ask("Post the delayed orders to #sales")
    real = graph._run_tool

    async def die(mcp, row):
        await real(mcp, row)
        async with session() as db:  # the send went through, but saving its result did not
            await db.execute(
                update(ToolCall).where(ToolCall.id == row.id).values(status="approved", result=None)
            )
            await db.commit()
        raise ProcessDied

    monkeypatch.setattr(graph, "_run_tool", die)
    _, calls = await look(run_id)
    async with session() as db:
        for call in calls:
            if call.status == "proposed":
                (await db.get(ToolCall, call.id)).status = "approved"
        await db.execute(update(Run).values(status="queued"))
        await db.commit()
    with pytest.raises(BaseExceptionGroup):
        await runner.advance(run_id)
    monkeypatch.setattr(graph, "_run_tool", real)
    assert len(connected.messages) == 1

    async with session() as db:
        await db.execute(update(Run).values(leased_at=now() - timedelta(hours=1)))
        await db.commit()
    assert await runner.unfinished_runs() == [run_id]
    await runner.advance(run_id)
    assert (await look(run_id))[0].status == "succeeded"
    assert len(connected.messages) == 1


async def test_cancelled_run_sends_nothing(connected):
    run_id = await ask(NOTIFY)
    async with session() as db:
        await services.cancel(db, run_id)
    await runner.advance(run_id)
    run, _ = await look(run_id)
    assert (run.status, connected.mails) == ("cancelled", [])


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("How much stock do we have of TWL-HOT?", "under the reorder point of 400"),
        ("Give me an overview of Tidewater Hotels", "Daniel Okafor. 2 orders: SO-88052 open"),
        ("What is the weather?", "running without a language model"),
    ],
)
async def test_other_questions(sandbox, question, expected):
    run, _ = await look(await ask(question))
    assert expected in run.answer


async def test_unknown_tool_and_turn_limit(sandbox, monkeypatch):
    seen = []

    class Loop:
        async def next(self, messages, tools):
            seen.append(messages)
            call = ToolRequest(f"c{len(seen)}", "delete_everything", {})
            block = {"type": "tool_use", "id": call.id, "name": call.name, "input": {}}
            return Turn([block], "", [call])

    monkeypatch.setattr(runner, "get_planner", Loop)
    run, calls = await look(await ask("loop"))
    assert run.answer.startswith("I stopped")
    assert (len(seen), calls) == (12, [])
    assert "no tool called" in seen[1][-1]["content"][0]["content"]
    # The history only grows, which the model's thinking blocks depend on.
    assert all(later[: len(earlier)] == earlier for earlier, later in itertools.pairwise(seen))


async def test_planner_failure_is_shown(sandbox, monkeypatch):
    class Broken:
        async def next(self, messages, tools):
            raise planner.PlannerUnavailable("The model could not be reached")

    monkeypatch.setattr(runner, "get_planner", Broken)
    run, _ = await look(await ask("anything"))
    assert (run.status, run.error) == ("failed", "The model could not be reached")


async def test_worker_takes_over_from_one_that_died(sandbox, monkeypatch):
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    await queue.ensure_group(redis)
    await queue.ensure_group(redis)  # a second worker starting is fine
    async with session() as db:
        run = Run(question="How much stock do we have of BTL-750?", started_by="x")
        db.add(run)
        await db.commit()
    await redis.xadd(queue.STREAM, {"run_id": run.id})

    assert len(await queue.take(redis, "dies", block_ms=1)) == 1  # taken, never acknowledged
    assert await queue.work(redis, "other", block_ms=1) == 0
    monkeypatch.setattr(queue, "LEASE", timedelta(0))
    assert await queue.work(redis, "other", block_ms=1) == 1
    assert (await look(run.id))[0].status == "succeeded"
    assert (await redis.xpending(queue.STREAM, queue.GROUP))["pending"] == 0


async def test_waiting_for_work_does_not_race_the_connection_timeout(monkeypatch):
    monkeypatch.setattr(queue, "_redis", None)
    settings = SimpleNamespace(redis_url="redis://127.0.0.1:6379/0")
    monkeypatch.setattr(queue, "get_settings", lambda: settings)
    options = queue.connect().connection_pool.connection_kwargs
    assert options["socket_timeout"] * 1000 > queue.BLOCK_MS


async def test_worker_survives_a_redis_timeout(database, monkeypatch):
    attempts = []

    async def work(redis, worker):
        attempts.append(worker)
        if len(attempts) == 1:
            raise RedisTimeoutError("Timeout reading from redis:6379")
        raise ProcessDied

    async def no_wait(seconds):
        pass

    monkeypatch.setattr(queue, "connect", lambda: fakeredis.FakeAsyncRedis(decode_responses=True))
    monkeypatch.setattr(queue, "work", work)
    monkeypatch.setattr(queue, "asyncio", SimpleNamespace(sleep=no_wait))
    with pytest.raises(ProcessDied):
        await queue.main()
    assert len(attempts) == 2
