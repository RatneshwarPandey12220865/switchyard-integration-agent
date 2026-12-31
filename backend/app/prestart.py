"""Run once before the API and workers start: migrate, then add LangGraph's tables and
one row for each connected system."""

import asyncio
import sys

from alembic import command
from alembic.config import Config

from app.agent.runner import prepare_checkpoints
from app.connectors import tokens
from app.db import session
from app.models import Connection


async def prepare() -> None:
    await prepare_checkpoints()
    async with session() as db:
        for system in tokens.SYSTEMS:
            if await db.get(Connection, system) is None:
                db.add(Connection(system=system, failures=0))
        await db.commit()


def main() -> None:
    command.upgrade(Config("alembic.ini"), "head")
    # psycopg cannot use the event loop that Windows picks by default.
    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    asyncio.run(prepare(), loop_factory=factory)


if __name__ == "__main__":
    main()
