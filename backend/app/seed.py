"""Demo accounts. Business data comes from the simulated systems, not from this database."""

import asyncio

from sqlalchemy import select

from app.config import get_settings
from app.connectors import tokens
from app.db import session
from app.models import Connection, User
from app.security import hash_password

PASSWORD = "switchyard-demo"
PEOPLE = [
    ("Leela Thomas", "leela@northline.example", "member"),
    ("Marcus Webb", "marcus@northline.example", "approver"),
    ("Asha Menon", "asha@northline.example", "admin"),
]


async def seed() -> bool:
    if get_settings().environment == "production":
        raise SystemExit("The demo accounts have a public password, so they are not for production")
    async with session() as db:
        if await db.scalar(select(User.id).limit(1)):
            return False
        password = hash_password(PASSWORD)
        for name, email, role in PEOPLE:
            db.add(User(name=name, email=email, role=role, password_hash=password))
        for system in tokens.SYSTEMS:
            if await db.get(Connection, system) is None:
                db.add(Connection(system=system, failures=0))
        await db.commit()
    return True


if __name__ == "__main__":
    print("Demo accounts added" if asyncio.run(seed()) else "Accounts exist, nothing changed")
