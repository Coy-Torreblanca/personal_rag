"""Require a Cloudflare Access login on every request (decision 0003).

Cloudflare Access signs each request it lets through with a JWT in the
``Cf-Access-Jwt-Assertion`` header. With ``API_AUTH=access`` (the default),
a request is refused unless that token is signed by the team's keys, is for
this application, was issued by the team domain and has not expired. Who may
log in is decided only by the Access policy; emails are not checked here.

``API_AUTH=none`` turns the check off, for development and until the tunnel
is deployed.
"""

from collections.abc import Callable, Mapping

import anyio
import jwt
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from logutil import get_logger

logger = get_logger(__name__)

HEADER = b"cf-access-jwt-assertion"
# Logged-in requests handled at once. Idle connections do not count.
MAX_IN_FLIGHT = 32

# Given a token, the public key that should have signed it.
KeyFor = Callable[[str], object]


def team_keys(team_domain: str) -> KeyFor:
    """Keys published by the Access team, re-read at least hourly.

    Only the published set is cached. PyJWT's per-key cache (``cache_keys``)
    never expires, so a withdrawn key would stay trusted until restart.
    """
    client = jwt.PyJWKClient(f"{team_domain}/cdn-cgi/access/certs", lifespan=3600)
    return lambda token: client.get_signing_key_from_jwt(token).key


class RequireAccess:
    """ASGI middleware that refuses requests without a valid Access token."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        team_domain: str,
        audience: str,
        key_for: KeyFor | None = None,
    ) -> None:
        self.app = app
        self.team_domain = team_domain
        self.audience = audience
        self.key_for = key_for or team_keys(team_domain)
        self.in_flight = 0

    def _valid(self, token: str) -> bool:
        try:
            jwt.decode(
                token,
                self.key_for(token),
                algorithms=["RS256"],
                audience=self.audience,
                issuer=self.team_domain,
                options={"require": ["exp", "iat", "iss", "aud"]},
            )
        except jwt.PyJWTError as error:
            logger.info("Access token refused: %s", type(error).__name__)
            return False
        return True

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        token = dict(scope["headers"]).get(HEADER, b"").decode("latin-1")
        # Fetching keys blocks, so the check runs off the event loop.
        valid = bool(token) and await anyio.to_thread.run_sync(self._valid, token)
        if not valid and scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if not valid:
            response = JSONResponse({"detail": "Login required"}, status_code=401)
        elif self.in_flight >= MAX_IN_FLIGHT:
            response = JSONResponse({"detail": "Too many requests"}, status_code=503)
        else:
            self.in_flight += 1
            try:
                await self.app(scope, receive, send)
            finally:
                self.in_flight -= 1
            return
        await response(scope, receive, send)


def access_settings(env: Mapping[str, str]) -> dict[str, str] | None:
    """Return the middleware settings, or ``None`` when the check is off.

    Raises:
        RuntimeError: if the settings are incomplete or unknown, so the API
            does not start without the protection it was asked for.
    """
    mode = env.get("API_AUTH") or "access"
    if mode == "none":
        return None
    if mode != "access":
        raise RuntimeError(f"API_AUTH must be 'access' or 'none', not {mode!r}")
    team_domain = env.get("ACCESS_TEAM_DOMAIN", "").rstrip("/")
    audience = env.get("ACCESS_AUD", "")
    if not team_domain.startswith("https://") or not audience:
        raise RuntimeError(
            "API_AUTH=access needs ACCESS_TEAM_DOMAIN (https://...) and ACCESS_AUD"
        )
    return {"team_domain": team_domain, "audience": audience}
