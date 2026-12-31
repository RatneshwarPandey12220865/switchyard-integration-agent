"""Create an account:  python -m app.add_user someone@example.com "Their Name" admin"""

import argparse
import asyncio
import getpass

from app.db import session
from app.models import User
from app.security import PERMISSIONS, hash_password


async def add(email: str, name: str, role: str, password: str) -> None:
    async with session() as db:
        user = User(
            email=email.lower(), name=name, role=role, password_hash=hash_password(password)
        )
        db.add(user)
        await db.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create a Switchyard account")
    parser.add_argument("email")
    parser.add_argument("name")
    parser.add_argument("role", choices=sorted(PERMISSIONS))
    given = parser.parse_args()
    asyncio.run(add(given.email, given.name, given.role, getpass.getpass("Password: ")))
