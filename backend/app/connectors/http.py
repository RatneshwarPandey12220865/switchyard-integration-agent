"""The one way this application talks to other systems.

It adds the token, refreshes it on a 401, waits when told to slow down, retries what is safe to
retry, stops calling a system that keeps failing, and records every request.
"""

import asyncio
import random
import time
from contextvars import ContextVar
from datetime import timedelta

import httpx
from sqlalchemy import update

from app.config import get_settings
from app.connectors import tokens
from app.connectors.errors import Refused, Unavailable
from app.db import session
from app.models import Connection, HttpCall, now

ATTEMPTS = 4
OPEN_AFTER = 5  # consecutive failures
OPEN_FOR = timedelta(seconds=30)
LONGEST_WAIT = 8.0

current_tool_call: ContextVar[str | None] = ContextVar("current_tool_call", default=None)
_client: httpx.AsyncClient | None = None


def client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            base_url=get_settings().systems_url, timeout=httpx.Timeout(2.5, connect=2.0)
        )
    return _client


async def close() -> None:
    if _client is not None:
        await _client.aclose()


async def _check_breaker(system: str) -> None:
    """Refuse at once while the breaker is open. After the pause one caller gets to try again."""
    async with session() as db:
        row = await db.get(Connection, system)
        if row is None or row.opened_at is None:
            return
        trial = await db.execute(
            update(Connection)
            .where(Connection.system == system, Connection.opened_at < now() - OPEN_FOR)
            .values(opened_at=now())
        )
        await db.commit()
        if not trial.rowcount:
            raise Unavailable(
                f"{tokens.NAMES[system]} has failed repeatedly, so calls to it are paused for "
                f"{int(OPEN_FOR.total_seconds())} seconds. Last error: {row.last_error}"
            )


async def _record_success(system: str) -> None:
    async with session() as db:
        await db.execute(
            update(Connection)
            .where(Connection.system == system)
            .values(failures=0, opened_at=None, last_error=None, last_success_at=now())
        )
        await db.commit()


async def _record_failure(system: str, message: str) -> None:
    async with session() as db:
        row = await db.get(Connection, system)
        if row is None:
            row = Connection(system=system, failures=0)
            db.add(row)
            await db.flush()
        await db.execute(
            update(Connection)
            .where(Connection.system == system)
            .values(failures=Connection.failures + 1, last_error=message)
        )
        await db.execute(
            update(Connection)
            .where(Connection.system == system, Connection.failures >= OPEN_AFTER)
            .values(opened_at=now())
        )
        await db.commit()


async def _log(system, method, path, attempt, started, status=None, error=None) -> None:
    async with session() as db:
        db.add(
            HttpCall(
                tool_call_id=current_tool_call.get(),
                system=system,
                method=method,
                path=path[:300],
                attempt=attempt,
                status_code=status,
                error=error,
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
        )
        await db.commit()


def _pause(attempt: int, retry_after: str | None = None) -> float:
    if retry_after and retry_after.isdigit():
        return min(float(retry_after), LONGEST_WAIT)
    # Full jitter, so that several workers do not come back at the same moment.
    return random.uniform(0.05, min(LONGEST_WAIT, 0.3 * 2**attempt))  # noqa: S311


async def call(
    system: str,
    method: str,
    path: str,
    *,
    params: dict | None = None,
    json: dict | None = None,
    idempotency_key: str | None = None,
) -> dict:
    if method != "GET" and idempotency_key is None:
        raise ValueError("A write needs an idempotency key, or a retry could repeat it")
    await _check_breaker(system)
    name, http = tokens.NAMES[system], client()
    rejected, problem = None, ""

    for attempt in range(1, ATTEMPTS + 1):
        try:
            token = await tokens.access_token(http, system, rejected)
        except Unavailable as error:
            problem = str(error)
            await _record_failure(system, problem)
            if attempt < ATTEMPTS:
                await asyncio.sleep(_pause(attempt))
            continue
        headers = {"authorization": f"Bearer {token}"}
        if idempotency_key:
            headers["idempotency-key"] = idempotency_key
        started = time.perf_counter()
        try:
            answer = await http.request(
                method, f"/{system}{path}", params=params, json=json, headers=headers
            )
        except httpx.HTTPError as error:
            problem = f"{name} did not answer ({type(error).__name__})"
            await _log(system, method, path, attempt, started, error=problem)
            await _record_failure(system, problem)
            if attempt < ATTEMPTS:
                await asyncio.sleep(_pause(attempt))
            continue

        await _log(system, method, path, attempt, started, status=answer.status_code)
        code = answer.status_code
        if code < 400:
            await _record_success(system)
            return answer.json()
        if code == 401 and rejected is None:
            rejected = token  # once: a second 401 with a fresh token is a real refusal
            continue
        if code != 429 and code < 500:
            detail = answer.text[:200]
            raise Refused(f"{name} refused the request ({code}): {detail}")
        if code == 429:  # busy, not broken, so this does not count towards the breaker
            problem = f"{name} is limiting our requests"
        else:
            problem = f"{name} answered {code}"
            await _record_failure(system, problem)
        if attempt < ATTEMPTS:
            await asyncio.sleep(_pause(attempt, answer.headers.get("retry-after")))

    raise Unavailable(f"{problem}. Tried {ATTEMPTS} times")
