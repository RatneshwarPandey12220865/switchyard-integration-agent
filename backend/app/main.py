import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from sqlalchemy import text

from app.agent.planner import planner_name
from app.agent.runner import unfinished_runs
from app.api import auth, connections, events, matches, runs
from app.config import get_settings
from app.connectors import http
from app.db import get_engine
from app.external_mcp import build_external_server
from app.queue import connect, dispatch, ensure_group, settle

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)

mcp_server = build_external_server()
mcp_app = mcp_server.streamable_http_app(stateless_http=True, json_response=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if get_settings().redis_url:
        await ensure_group(connect())
    elif get_settings().environment != "test":
        for run_id in await unfinished_runs():
            await dispatch(run_id)
    async with mcp_server.session_manager.run():
        yield
    await settle()
    await http.close()


app = FastAPI(title="Switchyard", version="0.1.0", lifespan=lifespan)
for module in (auth, runs, connections, matches, events):
    app.include_router(module.router)


@app.get("/api/health", tags=["health"])
async def health() -> dict:
    try:
        async with get_engine().connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception as error:
        raise HTTPException(503, "The database is not reachable") from error
    demo = get_settings().environment != "production"
    return {"status": "ok", "model": planner_name(), "demo": demo}


# Last, because it answers on every path that is not taken yet. It serves /mcp.
app.mount("/", mcp_app)
