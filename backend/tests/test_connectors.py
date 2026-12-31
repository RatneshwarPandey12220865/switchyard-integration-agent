import time
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from app.connectors import crm, erp, http, messages, tokens
from app.connectors.errors import NotConnected, Refused, Unavailable
from app.db import session
from app.models import Connection, HttpCall, now

from .conftest import sign_in


async def connection(system):
    async with session() as db:
        return await db.get(Connection, system)


async def test_reads_every_page_and_normalises(sandbox):
    accounts = await crm.find_accounts()
    assert len(accounts) == 10
    assert accounts[0].manager_email == "priya.raman@northline.example"

    orders = await erp.list_orders("open")
    assert len(orders) == 11
    late = next(order for order in orders if order.number == "SO-88052")
    assert (late.days_late, late.value) == (21, 264000.0)


async def test_tokens_are_encrypted_at_rest(sandbox):
    await crm.find_accounts()
    row = await connection("crm")
    assert not row.access_token.startswith("crm_")
    assert tokens._open(row.access_token) in sandbox.access_tokens


async def test_revoked_access_token_is_replaced_once(sandbox):
    await crm.find_accounts()
    sandbox.access_tokens.clear()
    assert len(await crm.find_accounts()) == 10


async def test_refresh_token_rotates(connected):
    first = (await connection("mail")).refresh_token
    connected.access_tokens.clear()
    await messages.send_email("a@example.com", "s", "b", key="1")
    assert (await connection("mail")).refresh_token != first
    assert len(connected.refresh_tokens) == 2  # one each for mail and chat


async def test_withdrawn_access_asks_for_a_new_sign_in(connected):
    connected.access_tokens.clear()
    connected.refresh_tokens.clear()
    with pytest.raises(NotConnected):
        await messages.send_email("a@example.com", "s", "b", key="1")
    assert (await connection("mail")).refresh_token is None


async def test_sign_in_state_works_once_and_only_for_its_owner(sandbox):
    state = tokens.begin_sign_in("mail", "admin")
    address = await state
    value = address.split("state=")[1].split("&")[0]
    with pytest.raises(NotConnected):
        await tokens.finish_sign_in(http.client(), "mail", value, "code", "someone-else", "e")
    with pytest.raises(NotConnected):
        await tokens.finish_sign_in(http.client(), "mail", value, "code", "admin", "e")
    await sign_in("mail")


async def test_retried_write_happens_once(connected):
    for _ in range(3):
        await messages.send_email("a@example.com", "Hello", "b", key="same")
    assert len(connected.mails) == 1


async def test_write_without_a_key_is_a_programming_error(connected):
    with pytest.raises(ValueError, match="idempotency key"):
        await http.call("mail", "POST", "/send", json={})


async def test_not_found_is_not_retried(sandbox):
    with pytest.raises(Refused):
        await erp.get_stock("NOPE-1")
    async with session() as db:
        assert len((await db.scalars(select(HttpCall))).all()) == 1


async def test_breaker_opens_then_lets_one_call_try_again(sandbox):
    await crm.find_accounts()
    sandbox.modes["crm"] = "down"
    for _ in range(2):
        with pytest.raises(Unavailable):
            await crm.find_accounts()
    assert (await connection("crm")).opened_at is not None

    async with session() as db:
        before = len((await db.scalars(select(HttpCall))).all())
    started = time.perf_counter()
    with pytest.raises(Unavailable, match="paused"):
        await crm.find_accounts()
    assert time.perf_counter() - started < 0.5
    async with session() as db:
        assert len((await db.scalars(select(HttpCall))).all()) == before

    sandbox.modes["crm"] = "ok"
    async with session() as db:
        await db.execute(update(Connection).values(opened_at=now() - timedelta(minutes=1)))
        await db.commit()
    assert len(await crm.find_accounts()) == 10
    assert (await connection("crm")).opened_at is None


async def test_rate_limit_does_not_open_the_breaker(sandbox):
    await crm.find_accounts()
    sandbox.modes["crm"] = "throttled"
    await http.call("crm", "GET", "/v1/accounts")  # uses up this second
    for _ in range(3):
        with pytest.raises(Unavailable, match="limiting"):
            await http.call("crm", "GET", "/v1/accounts")
    assert (await connection("crm")).opened_at is None
