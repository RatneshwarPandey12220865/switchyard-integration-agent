"""The read tools for MCP clients outside the application, such as a desktop assistant.

They sign in with a Switchyard session token. Write tools are not offered here: an action needs a
proposal in the application and a person to approve it.
"""

from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings

from app.config import get_settings
from app.db import session
from app.models import User
from app.security import read_token
from app.tools import build_server


class SessionTokens(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        claims = read_token(token)
        if claims is None:
            return None
        async with session() as db:
            user = await db.get(User, claims["sub"])
        if user is None or not user.active:
            return None
        return AccessToken(token=token, client_id=user.id, scopes=[], expires_at=claims["exp"])


def build_external_server():
    url = get_settings().public_url
    return build_server(
        writes=False,
        token_verifier=SessionTokens(),
        auth=AuthSettings(issuer_url=url, resource_server_url=f"{url}/mcp"),
    )
