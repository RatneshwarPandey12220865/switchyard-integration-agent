from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import session
from app.models import User
from app.security import PERMISSIONS, read_token

COOKIE = "switchyard_session"


async def get_db() -> AsyncIterator[AsyncSession]:
    async with session() as db:
        yield db


Db = Annotated[AsyncSession, Depends(get_db)]


async def current_user(request: Request, db: Db) -> User:
    header = request.headers.get("authorization", "")
    token = header.removeprefix("Bearer ") if header else request.cookies.get(COOKIE, "")
    claims = read_token(token)
    user = await db.get(User, claims["sub"]) if claims else None
    if user is None or not user.active:
        raise HTTPException(401, "Sign in to continue")
    return user


def require(permission: str):
    async def check(user: Annotated[User, Depends(current_user)]) -> User:
        if permission not in PERMISSIONS[user.role]:
            raise HTTPException(403, f"Your role ({user.role}) does not allow this")
        return user

    return check


Asker = Annotated[User, Depends(require("ask"))]
Approver = Annotated[User, Depends(require("approve"))]
Admin = Annotated[User, Depends(require("manage"))]
