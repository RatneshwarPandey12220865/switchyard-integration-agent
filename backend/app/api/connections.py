from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app.config import get_settings
from app.connectors import http, tokens
from app.connectors.errors import ConnectorError
from app.deps import Admin, Asker, Db
from app.models import Connection, now

router = APIRouter(prefix="/api/connections", tags=["connections"])
Personal = Literal["mail", "chat"]


async def _sandbox(method: str, path: str, body: dict | None = None) -> dict:
    if not get_settings().sandbox_controls:
        raise HTTPException(404, "The simulated systems are not in use")
    try:
        answer = await http.client().request(method, path, json=body)
        answer.raise_for_status()
    except httpx.HTTPError as error:
        raise HTTPException(502, "The simulated systems are not running") from error
    return answer.json()


@router.get("")
async def list_connections(db: Db, _: Asker) -> dict:
    rows = {row.system: row for row in await db.scalars(select(Connection))}
    modes = {}
    if get_settings().sandbox_controls:
        try:
            modes = (await _sandbox("GET", "/control"))["modes"]
        except HTTPException:
            modes = {}

    def describe(system: str) -> dict:
        row = rows.get(system)
        personal = system in tokens.PERSONAL
        paused = bool(row and row.opened_at and row.opened_at > now() - http.OPEN_FOR)
        if personal and not (row and row.refresh_token):
            state = "disconnected"
        elif paused:
            state = "paused"
        elif row and row.failures:
            state = "failing"
        else:
            state = "ready"
        return {
            "system": system,
            "name": tokens.NAMES[system],
            "sign_in": "person" if personal else "application",
            "state": state,
            "connected_by": row.connected_by if row else None,
            "last_success_at": row.last_success_at if row else None,
            "last_error": row.last_error if row else None,
            "sandbox_mode": modes.get(system),
        }

    return {
        "items": [describe(system) for system in tokens.SYSTEMS],
        "sandbox": get_settings().sandbox_controls,
    }


@router.get("/{system}/start")
async def start(system: Personal, user: Admin) -> RedirectResponse:
    path = await tokens.begin_sign_in(system, user.id)
    # In Docker the browser reaches the systems under another name than the API does.
    return RedirectResponse(f"{get_settings().browser_systems_url}{path}", 303)


@router.get("/{system}/callback")
async def callback(system: Personal, state: str, code: str, user: Admin) -> RedirectResponse:
    page = f"{get_settings().public_url}/connections"
    try:
        await tokens.finish_sign_in(http.client(), system, state, code, user.id, user.email)
    except ConnectorError:
        return RedirectResponse(f"{page}?problem={system}", 303)
    return RedirectResponse(f"{page}?connected={system}", 303)


@router.post("/{system}/disconnect", status_code=204)
async def disconnect(system: Personal, _: Admin) -> None:
    await tokens.disconnect(system)


@router.put("/{system}/sandbox")
async def set_sandbox_mode(
    system: Literal["crm", "erp", "mail", "chat"],
    mode: Literal["ok", "down", "slow", "throttled"],
    _: Admin,
) -> dict:
    return await _sandbox("PUT", f"/control/{system}", {"mode": mode})


@router.post("/erp/sandbox/delay")
async def delay_an_order(_: Admin) -> dict:
    return await _sandbox("POST", "/control/erp/delay", {"number": "SO-88063"})
