from fastapi import APIRouter, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select

from app.config import get_settings
from app.deps import COOKIE, Asker, Db
from app.models import User
from app.schemas import LoginIn, MeOut
from app.security import PERMISSIONS, hash_password, issue_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])
_UNKNOWN_USER_HASH = hash_password("no such user")


def _me(user: User) -> MeOut:
    permissions = sorted(PERMISSIONS[user.role])
    return MeOut(name=user.name, email=user.email, role=user.role, permissions=permissions)


@router.post("/login")
async def login(body: LoginIn, response: Response, db: Db) -> MeOut:
    user = await db.scalar(select(User).where(User.email == body.email.lower()))
    # Hash either way, so the timing does not reveal which addresses exist.
    stored = user.password_hash if user else _UNKNOWN_USER_HASH
    valid = await run_in_threadpool(verify_password, body.password, stored)
    if user is None or not valid or not user.active:
        raise HTTPException(401, "The email or password is wrong")
    settings = get_settings()
    response.set_cookie(
        COOKIE,
        issue_token(user.id),
        max_age=settings.session_hours * 3600,
        httponly=True,
        # Lax lets the cookie come back with the redirect that ends an OAuth sign-in.
        samesite="lax",
        secure=settings.environment == "production",
    )
    return _me(user)


@router.post("/logout", status_code=204)
async def logout(response: Response) -> None:
    response.delete_cookie(COOKIE)


@router.get("/me")
async def me(user: Asker) -> MeOut:
    return _me(user)
