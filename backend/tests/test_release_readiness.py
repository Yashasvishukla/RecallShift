import logging
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.main import app
from backend.tests.test_daily_practice import learner
from backend.tests.test_source_grounding import capture, database


def test_import_capacity_preserves_replay_and_serializes_admission(monkeypatch):
    monkeypatch.setenv("MAX_ACTIVE_IMPORTS", "1")
    client, _, _ = learner()
    other, _, _ = learner()
    bodies = [
        {"id": str(uuid4()), "kind": "text", "title": title, "passage": "Private source"}
        for title in ("First", "Second")
    ]
    with ThreadPoolExecutor() as pool:
        results = list(pool.map(lambda body: client.post("/sources", json=body), bodies))
    assert sorted(result.status_code for result in results) == [202, 429]
    first = next(i for i, result in enumerate(results) if result.status_code == 202)
    path = results[first].json()["status_url"]
    for key in (bodies[first]["id"], str(uuid4())):
        replay = client.post("/sources", json={**bodies[first], "id": key})
        assert replay.status_code == 202 and replay.json()["status_url"] == path

    independent_path, _ = capture(other)
    assert client.post(path + "/status?action=cancel").json()["status"] == "cancelled"
    accepted = client.post("/sources", json=bodies[1 - first])
    assert accepted.status_code == 202
    assert client.post(path + "/status?action=retry").status_code == 429
    assert client.get(path + "/status").json()["status"] == "cancelled"
    other_path = accepted.json()["status_url"]
    assert client.post(other_path + "/status?action=cancel").status_code == 200
    assert client.post(path + "/status?action=retry").json()["status"] == "queued"
    assert client.post(path + "/status?action=retry").json()["status"] == "queued"
    assert client.post(path + "/status?action=cancel").status_code == 200
    other.post(independent_path + "/status?action=cancel").raise_for_status()


def test_readiness_and_request_logs(monkeypatch, caplog):
    client, _, _ = learner()
    with caplog.at_level(logging.INFO, logger="uvicorn.error.recallshift"):
        response = client.get("/health/ready")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
        source_id = str(uuid4())
        assert client.get(f"/sources/{source_id}?q=private-phrase").status_code == 404
    assert len(caplog.records) == 1
    message = caplog.records[0].message
    assert '"/sources/{id}"' in message and '"status":404' in message
    assert "private-phrase" not in message and source_id not in message

    monkeypatch.delenv("DATABASE_URL")
    unauthenticated = TestClient(app)
    assert unauthenticated.get("/health/live").status_code == 200
    assert unauthenticated.get("/health/ready").status_code == 503
