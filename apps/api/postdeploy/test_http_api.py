"""The web API on the deployed site: upload, list, search, read, download, delete.

The tests share one uploaded file and run in file order; the last one deletes it.
"""

import uuid

import httpx
import pytest

from .conftest import new_note, query_for, wait_for


def test_requests_without_a_login_are_refused(anonymous: httpx.Client):
    assert anonymous.get("/api/documents").status_code == 401
    assert anonymous.delete(f"/api/documents/{uuid.uuid4()}").status_code == 401
    assert anonymous.post("/api/mcp", json={}).status_code == 401


@pytest.fixture(scope="module")
def stored(client: httpx.Client, owner: tuple[str, str]) -> dict:
    """Upload a random text file the way the web page does, and wait for it."""
    name, token, text = new_note()
    organization_id, user_id = owner
    upload = client.get(
        f"/api/documents/upload-url/{name}",
        params={"organization_id": organization_id, "user_id": user_id, "content_type": "text/plain"},
    )
    assert upload.status_code == 200, upload.text
    target = upload.json()
    # Raw bytes straight to storage, with no login: the link carries its own signature.
    put = httpx.put(target["url"], content=text.encode(), headers={"Content-Type": "text/plain"}, timeout=30)
    assert put.status_code in (200, 201), put.status_code
    process = client.post(f"/api/documents/{target['job_id']}/process")
    assert process.status_code == 200, process.text
    document_id = process.json()["document_id"]

    def finished():
        job = client.get(f"/api/processing-jobs/{target['job_id']}").json()
        assert job["status"] != "failed", job.get("error_message")
        return job if job["status"] == "completed" else None

    wait_for(finished, "the upload to finish processing")
    return {"id": document_id, "name": name, "token": token, "text": text}


def test_the_file_is_listed(client: httpx.Client, stored: dict):
    listed = client.get("/api/documents").json()
    match = [d for d in listed if d["id"] == stored["id"]]
    assert len(match) == 1
    assert match[0]["filename"] == stored["name"]
    assert match[0]["status"] == "processed"
    assert match[0]["file_size"] == len(stored["text"].encode())  # issue #23


def test_the_finished_job_has_its_times(client: httpx.Client, stored: dict):
    jobs = [j for j in client.get("/api/processing-jobs").json() if j["document_id"] == stored["id"]]
    assert jobs and jobs[0]["started_at"] and jobs[0]["completed_at"]  # issue #23


def test_search_finds_the_file(client: httpx.Client, stored: dict):
    def found():
        results = client.get("/api/documents/search", params={"query": query_for(stored["token"])})
        assert results.status_code == 200, results.text
        return any(r["id"] == stored["id"] for r in results.json()) or None

    wait_for(found, "search to find the new file", seconds=90)


def test_the_content_reads_back(client: httpx.Client, stored: dict):
    detail = client.get(f"/api/documents/{stored['id']}")
    assert detail.status_code == 200
    assert stored["token"] in (detail.json()["markdown_content"] or "")


def test_download_returns_the_same_bytes(client: httpx.Client, stored: dict):
    link = client.get(f"/api/documents/{stored['id']}/download")
    assert link.status_code == 200, link.text
    body = httpx.get(link.json()["url"], timeout=30)
    assert body.status_code == 200
    assert body.content == stored["text"].encode()


def test_zz_delete_removes_it_everywhere(client: httpx.Client, stored: dict):
    assert client.delete(f"/api/documents/{stored['id']}").status_code == 200
    assert client.get(f"/api/documents/{stored['id']}").status_code == 404
    assert stored["id"] not in [d["id"] for d in client.get("/api/documents").json()]
    results = client.get("/api/documents/search", params={"query": query_for(stored["token"])})
    assert stored["id"] not in [r["id"] for r in results.json()]
    assert client.get(f"/api/documents/{stored['id']}/download").status_code == 404
