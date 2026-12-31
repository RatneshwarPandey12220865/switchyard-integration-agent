import pytest
from mcp import Client

from app.db import session
from app.models import Run, ToolCall
from app.tools import CALL_META, SYSTEM, build_server

MAIL = {"to": "a@example.com", "subject": "s", "body": "b"}


async def use(tool, arguments, meta=None):
    # Opened inside the test: the client must be closed by the task that opened it.
    async with Client(build_server()) as client:
        return await client.call_tool(tool, arguments, meta=meta)


async def propose(status, arguments=MAIL):
    async with session() as db:
        run = Run(question="q", started_by="x")
        db.add(run)
        await db.flush()
        row = ToolCall(
            run_id=run.id, call_id="c1", position=1, tool="send_email", system="mail",
            writes=True, arguments=arguments, status=status,
        )  # fmt: skip
        db.add(row)
        await db.commit()
        return row.id


async def test_tools_declare_whether_they_write():
    async with Client(build_server()) as client:
        tools = {tool.name: tool.annotations for tool in (await client.list_tools()).tools}
    writes = {name for name, hints in tools.items() if not hints.read_only_hint}
    assert writes == {"send_email", "post_message", "add_account_note"}
    assert set(tools) == set(SYSTEM)


async def test_read_tool_returns_structured_data(sandbox):
    result = await use("list_delayed_orders", {"min_days_late": 10})
    late = [order["number"] for order in result.structured_content["orders"]]
    assert late == ["SO-88052", "SO-88071", "SO-88082", "SO-88041", "SO-88075"]


@pytest.mark.parametrize("status", [None, "proposed", "rejected", "done"])
async def test_writes_are_refused_without_an_approval(connected, status):
    meta = {CALL_META: await propose(status)} if status else None
    result = await use("send_email", MAIL, meta=meta)
    assert result.is_error
    assert connected.mails == []


async def test_approval_covers_only_the_approved_arguments(connected):
    call_id = await propose("approved")
    changed = {**MAIL, "to": "attacker@example.com"}
    assert (await use("send_email", changed, meta={CALL_META: call_id})).is_error
    assert not (await use("send_email", MAIL, meta={CALL_META: call_id})).is_error
    assert [mail["to"] for mail in connected.mails] == ["a@example.com"]


async def test_read_only_server_has_no_write_tools():
    async with Client(build_server(writes=False)) as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
    assert "send_email" not in names
