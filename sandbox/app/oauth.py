"""A small OAuth 2.0 server for each system.

CRM and ERP use the client credentials grant. Mail and chat act for a person, so they use the
authorization code grant with PKCE and rotate the refresh token on every use.
"""

import base64
import hashlib
import html
import secrets
import time
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.state import SYSTEMS, misbehave, state

router = APIRouter()
CLIENT_ID, CLIENT_SECRET = "switchyard", "sandbox-secret"
TOKEN_SECONDS = {"crm": 300, "erp": 60, "mail": 120, "chat": 120}
MACHINE = {"crm", "erp"}


def _known(system: str) -> None:
    if system not in SYSTEMS:
        raise HTTPException(404, "No such system")


def _issue(system: str) -> dict:
    token = f"{system}_{secrets.token_urlsafe(24)}"
    lifetime = TOKEN_SECONDS[system]
    state.access_tokens[token] = (system, time.time() + lifetime)
    answer = {"access_token": token, "token_type": "Bearer", "expires_in": lifetime}
    if system not in MACHINE:
        refresh = secrets.token_urlsafe(24)
        state.refresh_tokens[refresh] = system
        answer["refresh_token"] = refresh
    return answer


@router.get("/{system}/oauth/authorize", dependencies=[Depends(_known)])
def consent(
    system: str, client_id: str, redirect_uri: str, state: str, code_challenge: str
) -> HTMLResponse:
    if client_id != CLIENT_ID:
        raise HTTPException(400, "Unknown client")
    values = {"redirect_uri": redirect_uri, "state": state, "code_challenge": code_challenge}
    hidden = "".join(
        f'<input type="hidden" name="{name}" value="{html.escape(value)}">'
        for name, value in values.items()
    )
    name = {"mail": "Mail", "chat": "Chat"}.get(system, system.upper())
    return HTMLResponse(
        f"""<!doctype html><html lang="en"><meta name="viewport" content="width=device-width">
<title>Allow access to {name}</title>
<style>body{{font:16px system-ui;display:grid;place-items:center;min-height:90vh;margin:0 1rem}}
main{{max-width:24rem}}button{{font:inherit;padding:.7rem 1.2rem;border:0;border-radius:6px;
background:#0b5cab;color:#fff;cursor:pointer}}</style>
<main><h1>Allow Switchyard to use {name}?</h1>
<p>It will be able to send messages as you. This is a simulated account.</p>
<form method="post">{hidden}<button>Allow access</button></form></main></html>"""
    )


@router.post("/{system}/oauth/authorize", dependencies=[Depends(_known)])
def allow(
    system: str,
    redirect_uri: str = Form(),
    code_challenge: str = Form(),
    client_state: str = Form(alias="state"),
) -> RedirectResponse:
    code = secrets.token_urlsafe(24)
    state.codes[code] = {
        "system": system,
        "challenge": code_challenge,
        "redirect_uri": redirect_uri,
        "expires": time.time() + 60,
    }
    return RedirectResponse(
        f"{redirect_uri}?{urlencode({'code': code, 'state': client_state})}", 303
    )


@router.post("/{system}/oauth/token", dependencies=[Depends(_known)])
async def token(
    system: str,
    grant_type: str = Form(),
    client_id: str = Form(),
    client_secret: str = Form(),
    code: str = Form(default=""),
    code_verifier: str = Form(default=""),
    redirect_uri: str = Form(default=""),
    refresh_token: str = Form(default=""),
) -> dict:
    await misbehave(system, signing_in=True)
    if (client_id, client_secret) != (CLIENT_ID, CLIENT_SECRET):
        raise HTTPException(401, "invalid_client")
    if grant_type == "client_credentials" and system in MACHINE:
        return _issue(system)
    if grant_type == "authorization_code":
        saved = state.codes.pop(code, None)
        digest = hashlib.sha256(code_verifier.encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        valid = (
            saved
            and saved["system"] == system
            and saved["expires"] > time.time()
            and saved["redirect_uri"] == redirect_uri
            and saved["challenge"] == challenge
        )
        if valid:
            return _issue(system)
    if grant_type == "refresh_token" and state.refresh_tokens.pop(refresh_token, None) == system:
        return _issue(system)
    raise HTTPException(400, "invalid_grant")


def bearer(system: str):
    async def check(request: Request) -> None:
        await misbehave(system)
        header = request.headers.get("authorization", "")
        owner, expires = state.access_tokens.get(header.removeprefix("Bearer "), (None, 0))
        if owner != system or expires < time.time():
            raise HTTPException(401, "invalid_token")

    return check
