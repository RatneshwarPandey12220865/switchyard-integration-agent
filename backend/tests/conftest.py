import os
import sys
from importlib import import_module
from pathlib import Path

os.environ.setdefault("SWITCHYARD_DATABASE_URL", "sqlite+aiosqlite:///./test.db")
os.environ.update(
    SWITCHYARD_ENVIRONMENT="test",
    SWITCHYARD_LLM_PROVIDER="offline",
    SWITCHYARD_REDIS_URL="",
    SWITCHYARD_SYSTEMS_URL="http://systems.test",
)

import httpx
import pytest

from app import models
from app.connectors import http as connector_http
from app.connectors import tokens
from app.db import Base, get_engine, session


def _load_sandbox():
    """Import the sandbox from its own folder. It is also a package called `app`, so ours is put
    aside while it loads."""
    ours = {
        name: sys.modules.pop(name) for name in list(sys.modules) if name.split(".")[0] == "app"
    }
    folder = str(Path(__file__).parents[2] / "sandbox")
    sys.path.insert(0, folder)
    try:
        return import_module("app.main"), import_module("app.state")
    finally:
        sys.path.remove(folder)
        for name in [name for name in sys.modules if name.split(".")[0] == "app"]:
            del sys.modules[name]
        sys.modules.update(ours)


sandbox_main, sandbox_state = _load_sandbox()


@pytest.fixture
async def database():
    async with get_engine().begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    async with session() as db:
        db.add_all([models.Connection(system=system, failures=0) for system in tokens.SYSTEMS])
        await db.commit()


@pytest.fixture
async def sandbox(database, monkeypatch):
    """The simulated company, reached in memory instead of over the network."""
    sandbox_state.reset()
    transport = httpx.ASGITransport(app=sandbox_main.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://systems.test") as client:
        monkeypatch.setattr(connector_http, "_client", client)
        monkeypatch.setattr(connector_http, "_pause", lambda *_: 0)
        yield sandbox_state.state


@pytest.fixture
async def connected(sandbox):
    """Mail and chat signed in, the way an admin would do it."""
    for system in tokens.PERSONAL:
        await sign_in(system)
    return sandbox


async def sign_in(system):
    http = connector_http.client()
    address = httpx.URL(await tokens.begin_sign_in(system, "admin"))
    form = {name: address.params[name] for name in ("redirect_uri", "state", "code_challenge")}
    answer = await http.post(address.path, data=form)
    back = httpx.URL(answer.headers["location"]).params
    await tokens.finish_sign_in(
        http, system, back["state"], back["code"], "admin", "asha@northline.example"
    )
