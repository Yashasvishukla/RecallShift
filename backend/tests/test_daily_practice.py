import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from backend.main import app

HEADERS = {"X-RecallShift": "1"}
PASSAGE = "A B-tree keeps keys ordered so the database can scan a contiguous range."


@pytest.fixture(autouse=True)
def database(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setenv("COOKIE_SECURE", "false")


def learner():
    client = TestClient(app, headers=HEADERS)
    credentials = {"username": "Learner-" + uuid4().hex, "password": "example password only"}
    response = client.post("/auth/register", json=credentials)
    assert response.status_code == 201, response.text
    return client, credentials, response.json()["recovery_code"]


def note(client, decision="approved"):
    key = str(uuid4())
    body = {"id": key, "title": "B-tree", "passage": PASSAGE}
    for _ in range(2):
        assert client.post("/sources", json=body).status_code == 201
    action = {"version": 1, "decision": decision}
    if decision == "approved":
        action.update(prompt="Why does a B-tree support ranges?", reference=PASSAGE)
    for _ in range(2):
        result = client.post(f"/sources/{key}/decisions", json=action)
        assert result.status_code == 200, result.text
    return key


def session(client):
    result = client.post("/sessions", json={"key": str(uuid4())})
    assert result.status_code == 200, result.text
    return "/sessions/" + result.json()["id"]


def change(client, path, action, answer=""):
    s = client.get(path).json()
    response = client.patch(path + "/draft", json={
        "cursor": s["cursor"], "version": s["version"], "action": action, "answer": answer,
    })
    assert response.status_code == 200, response.text
    return response.json()


def attempt(s, rating):
    return {"cursor": s["cursor"], "version": s["version"], "key": str(uuid4()), "rating": rating,
            "item_id": s["question"]["id"], "revision": s["question"]["revision"],
            "prompt_version": s["question"]["prompt_version"]}


def test_first_review_pause_resume_and_lost_response():
    client, credentials, _ = learner()
    assert client.get("/revision/plan").json()["due_count"] == 0
    note(client, "rejected")
    assert client.get("/revision/plan").json()["due_count"] == 0
    source_id = note(client)
    assert client.get("/revision/plan").json()["items"][0]["id"] == source_id
    path = session(client)
    assert client.get(path).json()["question"]["reference"] is None

    answer = "Sorted keys allow a range scan."
    paused = change(client, path, "pause", answer)
    assert paused["status"] == "paused"
    second_device = TestClient(app, headers=HEADERS)
    assert second_device.post("/auth/login", json=credentials).status_code == 200
    assert session(second_device) == path
    resumed = change(second_device, path, "resume")
    assert resumed["answer"] == answer
    assert resumed["question"]["reference"] is None

    revealed = change(second_device, path, "reveal", answer)
    assert revealed["question"]["reference"] == PASSAGE
    payload = attempt(revealed, "Good")
    second_device.post(path + "/attempts", json=payload).raise_for_status()
    retry = client.post(path + "/attempts", json=payload)
    assert retry.status_code == 200, retry.text
    assert client.post(path + "/attempts", json={**payload, "rating": "Easy"}).status_code == 409

    rows = client.get("/history").json()
    assert len(rows) == 1
    reviewed = datetime.fromisoformat(rows[0]["reviewed_at"])
    due = datetime.fromisoformat(rows[0]["due_at"])
    assert due == reviewed + timedelta(minutes=10)
    assert due.utcoffset() == timedelta(0)
    assert rows[0]["answer"] == answer and rows[0]["origin"] == "self"
    assert retry.json()["due_at"] == rows[0]["due_at"]
    assert client.get(path).json()["status"] == "complete"
    assert client.get("/revision/plan").json()["next_due"] == rows[0]["due_at"]


def test_missed_recall_and_concurrent_ratings():
    client, credentials, _ = learner()
    note(client)
    path = session(client)
    revealed = change(client, path, "miss")
    assert client.post(path + "/attempts", json=attempt(revealed, "Good")).status_code == 422
    second_device = TestClient(app, headers=HEADERS)
    second_device.post("/auth/login", json=credentials).raise_for_status()
    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(device.post, path + "/attempts", json=attempt(revealed, "Again"))
                   for device in (client, second_device)]
    assert sorted(r.result().status_code for r in futures) == [200, 409]
    rows = client.get("/history").json()
    assert len(rows) == 1 and rows[0]["missed"]
    assert datetime.fromisoformat(rows[0]["due_at"]) - datetime.fromisoformat(rows[0]["reviewed_at"]) == timedelta(minutes=1)


def test_owner_isolation_and_append_only_attempts():
    client, _, _ = learner()
    other, _, _ = learner()
    source_id = note(client)
    path = session(client)
    revealed = change(client, path, "reveal", "Sorted keys support range scans.")
    client.post(path + "/attempts", json=attempt(revealed, "Good")).raise_for_status()

    assert other.get("/sources").json() == []
    assert other.get("/history").json() == []
    assert other.get("/sources/" + source_id).status_code == 404
    assert other.get(path).status_code == 404
    assert other.get("/history?session_id=" + path.split("/")[-1]).status_code == 404

    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        user = other.get("/me").json()["id"]
        db.execute("SELECT set_config('app.owner',%s,true)", (user,))
        assert db.execute("SELECT id FROM sources WHERE id=%s", (source_id,)).fetchone() is None
        with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
            db.execute("DELETE FROM attempts")


def test_recovery_rotates_credentials_and_revokes_sign_ins():
    client, credentials, code = learner()
    recovery = TestClient(app, headers=HEADERS)
    body = {**credentials, "recovery_code": code, "password": "an updated example password"}
    result = recovery.post("/auth/recover", json=body)
    assert result.status_code == 200 and result.json()["recovery_code"] != code
    assert client.get("/me").status_code == 401
    assert client.post("/auth/login", json=credentials).status_code == 401
    assert recovery.post("/auth/recover", json=body).status_code == 401
    assert recovery.get("/me").status_code == 200
