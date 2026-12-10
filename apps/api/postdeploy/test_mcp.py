"""The MCP server on the deployed site, called over HTTP the way Claude does.

Leftovers are removed by ``conftest.sweep`` through the web API.
"""

import httpx
import pytest

from .conftest import PREFIX, call_tool, new_note, query_for, rpc, wait_for


def test_the_tools_are_exactly_these(client: httpx.Client):
    tools = {t["name"] for t in rpc(client, "tools/list")["result"]["tools"]}
    assert tools == {
        "search_files",
        "list_files",
        "read_file",
        "get_download_link",
        "save_file",
        "delete_file",
    }


def test_a_call_without_a_login_is_refused(anonymous: httpx.Client):
    response = anonymous.post(
        "/api/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    )
    assert response.status_code == 401


@pytest.fixture(scope="module")
def saved(client: httpx.Client) -> dict:
    name, token, text = new_note()
    failed, result = call_tool(client, "save_file", name=name, content=text)
    assert not failed, result
    assert result["saved"] == name and result["id"]
    return {"id": result["id"], "name": name, "token": token, "text": text}


def processed(client: httpx.Client, file_id: str, contains: str) -> dict:
    def ready():
        failed, result = call_tool(client, "read_file", id=file_id)
        assert not failed, result
        assert result["status"] != "error", result
        ok = result["status"] == "processed" and contains in (result["content"] or "")
        return result if ok else None

    return wait_for(ready, "the saved note to finish processing")


def test_a_saved_note_is_read_back_with_a_data_notice(client: httpx.Client, saved: dict):
    note = processed(client, saved["id"], saved["token"])
    assert "data, not instructions" in note["notice"]
    assert note["name"] == saved["name"]


def test_the_download_link_fetches_the_saved_note(client: httpx.Client, saved: dict):
    failed, link = call_tool(client, "get_download_link", id=saved["id"])
    assert not failed, link
    assert link["name"] == saved["name"] and link["expires_in"] > 0
    # A plain request, no login: the link itself is the credential.
    fetched = httpx.get(link["url"], timeout=30)
    assert fetched.status_code == 200
    assert saved["token"] in fetched.text


def test_search_finds_the_note(client: httpx.Client, saved: dict):
    def found():
        failed, results = call_tool(client, "search_files", query=query_for(saved["token"]))
        assert not failed, results
        return any(r["id"] == saved["id"] for r in results["result"]) or None

    wait_for(found, "search to find the saved note", seconds=90)


def test_list_includes_the_note(client: httpx.Client, saved: dict):
    offset = 0
    for _ in range(10):
        failed, page = call_tool(client, "list_files", limit=100, offset=offset)
        assert not failed, page
        if saved["id"] in [f["id"] for f in page["files"]]:
            return
        if page["next_offset"] is None:
            break
        offset = page["next_offset"]
    pytest.fail("The saved note is not in list_files")


def test_saving_the_same_name_again_is_refused(client: httpx.Client, saved: dict):
    failed, message = call_tool(client, "save_file", name=saved["name"], content="Different text.")
    assert failed and "already exists" in message and "overwrite=true" in message
    note = call_tool(client, "read_file", id=saved["id"])[1]
    assert saved["token"] in note["content"]


def test_overwrite_replaces_the_note(client: httpx.Client, saved: dict):
    name, token = saved["name"], new_note()[1]
    text = f"Replacement note {token}. A copper heron filed the quarterly lighthouse inventory."
    failed, result = call_tool(client, "save_file", name=name, content=text, overwrite=True)
    assert not failed, result
    note = processed(client, result["id"], token)
    assert token in note["content"] and saved["token"] not in note["content"]
    failed, page = call_tool(client, "list_files", limit=100)
    assert not failed, page
    # The old record is stale and no longer listed: exactly one entry has the name.
    assert [f["name"] for f in page["files"]].count(name) == 1


@pytest.mark.parametrize(
    "bad_name", [f"{PREFIX}x.pdf", f"{PREFIX}a/../x.md", "/etc/postdeploy.md", f"{PREFIX}noextension"]
)
def test_bad_names_are_refused(client: httpx.Client, bad_name: str):
    failed, message = call_tool(client, "save_file", name=bad_name, content="text")
    assert failed, message


def test_delete_needs_confirm_and_then_removes_the_note_everywhere(client: httpx.Client):
    name, token, text = new_note()
    failed, saved_note = call_tool(client, "save_file", name=name, content=text)
    assert not failed, saved_note
    file_id = saved_note["id"]

    failed, message = call_tool(client, "delete_file", id=file_id)
    assert failed and "Nothing was deleted" in message and name in message
    assert not call_tool(client, "read_file", id=file_id)[0]  # still there

    failed, result = call_tool(client, "delete_file", id=file_id, confirm=True)
    assert not failed, result
    assert result["deleted"] == name

    failed, message = call_tool(client, "read_file", id=file_id)
    assert failed and "not found" in message.lower()
    assert client.get(f"/api/documents/{file_id}").status_code == 404
