"""OAuth tokens for each system: obtaining, encrypting, refreshing.

CRM and ERP use the client credentials grant. Mail and chat act for a person, so an admin signs in
through the authorization code grant with PKCE, and the refresh token changes on every use.
"""

import asyncio
import base64
import hashlib
import secrets
from collections import defaultdict
from datetime import timedelta
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete, select

from app.config import get_settings
from app.connectors.errors import NotConnected, Unavailable
from app.db import session
from app.models import Connection, OAuthAttempt, now

MACHINE = ("crm", "erp")
PERSONAL = ("mail", "chat")
SYSTEMS = MACHINE + PERSONAL
NAMES = {"crm": "CRM", "erp": "ERP", "mail": "Mail", "chat": "Chat"}

# Refresh a little early, so a token does not expire between the check and the request.
_MARGIN = timedelta(seconds=10)
_locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def _seal(value: str) -> str:
    return Fernet(get_settings().token_key).encrypt(value.encode()).decode()


def _open(value: str) -> str:
    try:
        return Fernet(get_settings().token_key).decrypt(value.encode()).decode()
    except InvalidToken as error:
        raise NotConnected("The stored sign-in cannot be read. Connect the system again") from error


def redirect_uri(system: str) -> str:
    return f"{get_settings().public_url}/api/connections/{system}/callback"


async def _request(http: httpx.AsyncClient, system: str, form: dict) -> dict:
    settings = get_settings()
    credentials = {
        "client_id": settings.oauth_client_id,
        "client_secret": settings.oauth_client_secret,
    }
    try:
        answer = await http.post(f"/{system}/oauth/token", data={**form, **credentials})
    except httpx.HTTPError as error:
        raise Unavailable(f"{NAMES[system]} is not answering sign-in requests") from error
    if answer.status_code >= 500 or answer.status_code == 429:
        raise Unavailable(f"{NAMES[system]} is not answering sign-in requests")
    if answer.status_code != 200:
        raise NotConnected(f"{NAMES[system]} no longer accepts our sign-in. Connect it again")
    return answer.json()


def _store(connection: Connection, answer: dict) -> None:
    connection.access_token = _seal(answer["access_token"])
    if "refresh_token" in answer:
        connection.refresh_token = _seal(answer["refresh_token"])
    connection.expires_at = now() + timedelta(seconds=answer["expires_in"])


async def access_token(http: httpx.AsyncClient, system: str, rejected: str | None = None) -> str:
    """Return a usable token. Pass the token that got a 401 as `rejected` to force a new one.

    Refresh tokens work once, so two refreshes at the same time would lock us out. The asyncio lock
    covers this process and the row lock covers the others; whoever comes second finds the new
    token already saved.
    """
    async with _locks[system], session() as db:
        row = await db.scalar(
            select(Connection).where(Connection.system == system).with_for_update()
        )
        if row is None:
            row = Connection(system=system, failures=0)
            db.add(row)
        if row.access_token and row.expires_at and row.expires_at - _MARGIN > now():
            current = _open(row.access_token)
            if current != rejected:
                return current

        if system in MACHINE:
            form = {"grant_type": "client_credentials"}
        elif row.refresh_token:
            form = {"grant_type": "refresh_token", "refresh_token": _open(row.refresh_token)}
        else:
            raise NotConnected(f"{NAMES[system]} is not connected. An admin can connect it")
        try:
            _store(row, await _request(http, system, form))
        except NotConnected:
            row.access_token = row.refresh_token = row.expires_at = None
            await db.commit()
            raise
        await db.commit()
        return _open(row.access_token)


async def begin_sign_in(system: str, user_id: str) -> str:
    """Return the address of the other system's consent page."""
    verifier, state = secrets.token_urlsafe(48), secrets.token_urlsafe(24)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    async with session() as db:
        await db.execute(
            delete(OAuthAttempt).where(OAuthAttempt.created_at < now() - timedelta(minutes=10))
        )
        db.add(OAuthAttempt(state=state, system=system, verifier=_seal(verifier), user_id=user_id))
        await db.commit()
    query = {
        "response_type": "code",
        "client_id": get_settings().oauth_client_id,
        "redirect_uri": redirect_uri(system),
        "state": state,
        "code_challenge": challenge.rstrip(b"=").decode(),
        "code_challenge_method": "S256",
    }
    return f"/{system}/oauth/authorize?{urlencode(query)}"


async def finish_sign_in(
    http: httpx.AsyncClient, system: str, state: str, code: str, user_id: str, email: str
) -> None:
    async with session() as db:
        attempt = await db.get(OAuthAttempt, state)
        # The state must exist, be recent and belong to the person who began the sign-in.
        valid = (
            attempt is not None
            and attempt.system == system
            and attempt.user_id == user_id
            and attempt.created_at > now() - timedelta(minutes=10)
        )
        if attempt:
            await db.delete(attempt)
            await db.commit()
        if not valid:
            raise NotConnected("This sign-in link has expired. Start again from Connections")
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": _open(attempt.verifier),
            "redirect_uri": redirect_uri(system),
        }
        answer = await _request(http, system, form)
        row = await db.get(Connection, system) or Connection(system=system)
        _store(row, answer)
        row.connected_by, row.failures, row.opened_at, row.last_error = email, 0, None, None
        db.add(row)
        await db.commit()


async def disconnect(system: str) -> None:
    async with session() as db:
        row = await db.get(Connection, system)
        if row:
            row.access_token = row.refresh_token = row.expires_at = row.connected_by = None
            await db.commit()
