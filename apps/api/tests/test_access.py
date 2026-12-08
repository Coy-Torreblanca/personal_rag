"""The login check: only a valid Cloudflare Access token gets through."""

import asyncio
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from src.access import MAX_IN_FLIGHT, RequireAccess, access_settings, team_keys

TEAM = "https://team.example.com"
AUD = "this-application"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(key=KEY, algorithm="RS256", drop=None, **changes) -> str:
    now = int(time.time())
    claims = {"iss": TEAM, "aud": [AUD], "iat": now, "exp": now + 60, **changes}
    claims.pop(drop, None)
    return jwt.encode(claims, key, algorithm=algorithm)


async def get(headers: dict[str, str]) -> int:
    app = FastAPI()
    app.get("/secret")(lambda: {"ok": True})
    app.add_middleware(
        RequireAccess,
        team_domain=TEAM,
        audience=AUD,
        key_for=lambda _: KEY.public_key(),
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        return (await client.get("/secret", headers=headers)).status_code


async def test_valid_token_is_let_through():
    assert await get({"Cf-Access-Jwt-Assertion": token()}) == 200


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": f"Bearer {token()}"},
        {"Cf-Access-Jwt-Assertion": "not-a-token"},
        {"Cf-Access-Jwt-Assertion": token(key=OTHER_KEY)},
        {"Cf-Access-Jwt-Assertion": token(key="x" * 32, algorithm="HS256")},
        {"Cf-Access-Jwt-Assertion": token(key=None, algorithm="none")},
        {"Cf-Access-Jwt-Assertion": token(exp=int(time.time()) - 5)},
        {"Cf-Access-Jwt-Assertion": token(aud=["another-application"])},
        {"Cf-Access-Jwt-Assertion": token(iss="https://other.example.com")},
        {"Cf-Access-Jwt-Assertion": token(drop="exp")},
    ],
)
async def test_anything_else_is_refused(headers):
    assert await get(headers) == 401


def test_the_check_is_on_unless_turned_off():
    with pytest.raises(RuntimeError):
        access_settings({})
    assert access_settings({"API_AUTH": "none"}) is None
    assert access_settings({"ACCESS_TEAM_DOMAIN": TEAM + "/", "ACCESS_AUD": AUD}) == {
        "team_domain": TEAM,
        "audience": AUD,
    }


@pytest.mark.parametrize(
    "env",
    [
        # Otherwise complete, so only the unknown mode can be the reason.
        {"API_AUTH": "off", "ACCESS_TEAM_DOMAIN": TEAM, "ACCESS_AUD": AUD},
        {"ACCESS_TEAM_DOMAIN": TEAM},
        {"ACCESS_AUD": AUD},
        {"ACCESS_TEAM_DOMAIN": "team.example.com", "ACCESS_AUD": AUD},
    ],
)
def test_incomplete_settings_stop_the_api(env):
    with pytest.raises(RuntimeError):
        access_settings(env)


def test_team_keys_come_from_the_team_and_withdrawn_keys_expire(monkeypatch):
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
    other = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(OTHER_KEY.public_key()))
    published = [{**jwk, "kid": "old", "use": "sig"}]
    urls = []

    def fetch(opener, request, *args, **kwargs):
        urls.append(request.full_url)
        return io.BytesIO(json.dumps({"keys": published}).encode())

    clock = [1000.0]
    monkeypatch.setattr("urllib.request.OpenerDirector.open", fetch)
    monkeypatch.setattr("time.monotonic", lambda: clock[0])
    key_for = team_keys(TEAM)
    signed = jwt.encode({}, KEY, algorithm="RS256", headers={"kid": "old"})

    assert key_for(signed)
    assert urls == [f"{TEAM}/cdn-cgi/access/certs"]

    published[:] = [{**other, "kid": "new", "use": "sig"}]
    clock[0] += 3601
    with pytest.raises(jwt.PyJWTError):
        key_for(signed)


async def test_requests_beyond_the_cap_are_turned_away():
    release = asyncio.Event()
    app = FastAPI()

    @app.get("/slow")
    async def slow():
        await release.wait()

    app.add_middleware(
        RequireAccess,
        team_domain=TEAM,
        audience=AUD,
        key_for=lambda _: KEY.public_key(),
    )
    headers = {"Cf-Access-Jwt-Assertion": token()}
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        calls = [
            asyncio.create_task(client.get("/slow", headers=headers))
            for _ in range(MAX_IN_FLIGHT + 1)
        ]
        done, _ = await asyncio.wait(
            calls, timeout=10, return_when=asyncio.FIRST_COMPLETED
        )
        assert [call.result().status_code for call in done] == [503]
        release.set()
        statuses = sorted([(await call).status_code for call in calls])
        assert statuses == [200] * MAX_IN_FLIGHT + [503]
        # Finished requests free their places.
        assert (await client.get("/slow", headers=headers)).status_code == 200


async def test_a_failed_request_frees_its_place():
    app = FastAPI()

    @app.get("/fail")
    async def fail():
        raise ValueError("boom")

    app.get("/ok")(lambda: {"ok": True})
    app.add_middleware(
        RequireAccess,
        team_domain=TEAM,
        audience=AUD,
        key_for=lambda _: KEY.public_key(),
    )
    headers = {"Cf-Access-Jwt-Assertion": token()}
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for _ in range(MAX_IN_FLIGHT + 1):
            assert (await client.get("/fail", headers=headers)).status_code == 500
        assert (await client.get("/ok", headers=headers)).status_code == 200


@pytest.mark.parametrize("headers", [[], [(b"cf-access-jwt-assertion", b"junk")]])
async def test_a_websocket_without_a_valid_token_is_closed(headers):
    reached, sent = [], []

    async def inner(scope, receive, send):
        reached.append(scope)

    async def receive():
        return {"type": "websocket.connect"}

    async def send(message):
        sent.append(message)

    check = RequireAccess(
        inner, team_domain=TEAM, audience=AUD, key_for=lambda _: KEY.public_key()
    )
    await check({"type": "websocket", "headers": headers}, receive, send)
    assert reached == []
    assert sent == [{"type": "websocket.close", "code": 1008}]


def test_compose_leaves_the_check_off_until_the_tunnel_is_deployed():
    compose = (Path(__file__).resolve().parents[3] / "docker-compose.yml").read_text()
    assert "API_AUTH: ${API_AUTH:-none}" in compose


# Imports the real app in a fresh process and calls every route without a token.
EVERY_ROUTE = """
import re
from fastapi.testclient import TestClient
from src.main import app

client = TestClient(app)
calls = [("GET", "/"), ("GET", "/health"), ("GET", "/docs"), ("GET", "/openapi.json")]
for path, operations in app.openapi()["paths"].items():
    calls += [(m.upper(), re.sub(r"{[^}]+}", "x", path)) for m in operations]
assert len(calls) > 10, calls
let_through = [c for c in calls if client.request(*c).status_code != 401]
assert not let_through, let_through

# CORS wraps the check: the browser's preflight passes and can read a refusal.
origin = {"Origin": "http://localhost:3000"}
preflight = client.options(
    "/api/documents", headers={**origin, "Access-Control-Request-Method": "GET"}
)
assert preflight.status_code == 200, preflight.status_code
refused = client.get("/api/documents", headers=origin)
assert refused.status_code == 401
assert refused.headers["access-control-allow-origin"] == origin["Origin"]
"""


def test_every_route_of_the_real_app_needs_a_login():
    env = {k: v for k, v in os.environ.items() if k != "API_AUTH"}
    env["CORS_ALLOWED_ORIGINS"] = "http://localhost:3000"
    env |= {"ACCESS_TEAM_DOMAIN": TEAM, "ACCESS_AUD": AUD}
    result = subprocess.run(
        [sys.executable, "-c", EVERY_ROUTE],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
