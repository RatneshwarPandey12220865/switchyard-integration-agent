import hashlib
import hmac
import time
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError

from app.config import get_settings

_hasher = PasswordHasher()

PERMISSIONS: dict[str, set[str]] = {
    "member": {"ask"},
    "approver": {"ask", "approve"},
    "admin": {"ask", "approve", "manage"},
}


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (Argon2Error, InvalidHashError):
        return False


def issue_token(user_id: str) -> str:
    settings = get_settings()
    expires = datetime.now(UTC) + timedelta(hours=settings.session_hours)
    claims = {"sub": user_id, "exp": expires}
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")


def read_token(token: str) -> dict | None:
    try:
        return jwt.decode(
            token,
            get_settings().jwt_secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub"]},
        )
    except jwt.InvalidTokenError:
        return None


def verify_event(secret: str, timestamp: str, body: bytes, signature: str) -> bool:
    """Check an ERP webhook. The timestamp is part of the signature, so an old message cannot be
    sent again later."""
    if not timestamp.isdigit() or abs(time.time() - int(timestamp)) > 300:
        return False
    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return hmac.compare_digest(expected.hexdigest(), signature)
