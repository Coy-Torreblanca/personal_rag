"""Shared setup for the post-deploy tests.

These run against the real, deployed site (never in CI). They need:

- ``SMOKE_BASE_URL``: e.g. ``https://files.coydiego.com``
- ``SMOKE_ACCESS_CLIENT_ID`` / ``SMOKE_ACCESS_CLIENT_SECRET``: a Cloudflare
  Access service token allowed by the application's policy
- optional ``SMOKE_ORGANIZATION_ID`` / ``SMOKE_USER_ID``: otherwise taken from
  the first stored document

Without them every test is skipped. Everything a run creates has a name that
starts with ``postdeploy-`` and is deleted afterwards, also after a failure
and from earlier crashed runs.
"""

import json
import os
import time
import uuid
from collections.abc import Callable, Iterator
from typing import Any, TypeVar

import httpx
import pytest

PREFIX = "postdeploy-"
WAIT_SECONDS = 240
T = TypeVar("T")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    missing = [
        name
        for name in (
            "SMOKE_BASE_URL",
            "SMOKE_ACCESS_CLIENT_ID",
            "SMOKE_ACCESS_CLIENT_SECRET",
        )
        if not os.environ.get(name)
    ]
    if missing:
        skip = pytest.mark.skip(reason=f"post-deploy settings missing: {missing}")
        for item in items:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def base_url() -> str:
    return os.environ["SMOKE_BASE_URL"].rstrip("/")


@pytest.fixture(scope="session")
def anonymous(base_url: str) -> Iterator[httpx.Client]:
    """A client with no credentials at all."""
    with httpx.Client(base_url=base_url, timeout=30) as client:
        yield client


@pytest.fixture(scope="session")
def client(base_url: str) -> Iterator[httpx.Client]:
    """A client that logs in with the service token."""
    headers = {
        "CF-Access-Client-Id": os.environ["SMOKE_ACCESS_CLIENT_ID"],
        "CF-Access-Client-Secret": os.environ["SMOKE_ACCESS_CLIENT_SECRET"],
    }
    with httpx.Client(base_url=base_url, headers=headers, timeout=30) as session:
        yield session


@pytest.fixture(scope="session")
def owner(client: httpx.Client) -> tuple[str, str]:
    """The organization and user the web page uploads under."""
    if os.environ.get("SMOKE_ORGANIZATION_ID") and os.environ.get("SMOKE_USER_ID"):
        return os.environ["SMOKE_ORGANIZATION_ID"], os.environ["SMOKE_USER_ID"]
    documents = client.get("/api/documents")
    documents.raise_for_status()
    if not documents.json():
        pytest.fail("No documents to take the owner ids from; set SMOKE_ORGANIZATION_ID and SMOKE_USER_ID")
    first = documents.json()[0]
    return first["organization_id"], first["user_id"]


@pytest.fixture(scope="session", autouse=True)
def sweep(client: httpx.Client) -> Iterator[None]:
    """Delete every ``postdeploy-`` document before and after the run."""

    def remove_all() -> list[str]:
        left = []
        listed = client.get("/api/documents")
        listed.raise_for_status()
        for document in listed.json():
            if document["filename"].startswith(PREFIX):
                response = client.delete(f"/api/documents/{document['id']}")
                if response.status_code not in (200, 404):
                    left.append(f"{document['filename']}: {response.status_code}")
        return left

    remove_all()
    yield
    leftovers = remove_all()
    still_there = [
        d["filename"]
        for d in client.get("/api/documents").json()
        if d["filename"].startswith(PREFIX)
    ]
    assert not leftovers and not still_there, f"cleanup failed: {leftovers or still_there}"


def new_note() -> tuple[str, str, str]:
    """A unique file name, a unique token and text that contains the token."""
    token = uuid.uuid4().hex
    text = (
        f"Canary note {token}. A copper heron filed the quarterly lighthouse "
        "inventory and mailed the receipt to the harbour office."
    )
    return f"{PREFIX}{token[:12]}.txt", token, text


def query_for(token: str) -> str:
    return f"copper heron lighthouse inventory canary {token}"


def wait_for(check: Callable[[], T | None], what: str, seconds: int = WAIT_SECONDS) -> T:
    """Call ``check`` until it returns something other than None or False."""
    deadline = time.monotonic() + seconds
    while True:
        result = check()
        if result:
            return result
        if time.monotonic() > deadline:
            pytest.fail(f"Timed out after {seconds}s waiting for {what}")
        time.sleep(3)


def rpc(client: httpx.Client, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    response = client.post(
        "/api/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
        headers={"Accept": "application/json, text/event-stream"},
    )
    response.raise_for_status()
    return response.json()


def call_tool(client: httpx.Client, tool: str, **arguments: Any) -> tuple[bool, Any]:
    """Call an MCP tool. Returns (is_error, data or the error text)."""
    result = rpc(client, "tools/call", {"name": tool, "arguments": arguments})["result"]
    text = "".join(part.get("text", "") for part in result.get("content", []))
    if result.get("isError"):
        return True, text
    structured = result.get("structuredContent")
    return False, structured if structured is not None else json.loads(text)
