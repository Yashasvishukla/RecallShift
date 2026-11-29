import base64
import os
import socket
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock
from uuid import uuid4

import pymupdf
import pytest

from backend import import_worker, retrieval
from backend.candidates import Proposal
from backend.embeddings import DIMENSIONS
from backend.extraction import PIPELINE
from backend.parsing import ImportFailure, public_socket, web_address
from backend.tests.test_daily_practice import learner

PASSAGE = "An inverted index stores a posting list of document identifiers for each term."
QUESTION = "What does an inverted index store for each term?"


@pytest.fixture(autouse=True)
def database(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setenv("WORKER_DATABASE_URL", os.environ["TEST_WORKER_DATABASE_URL"])
    monkeypatch.setenv("COOKIE_SECURE", "false")
    monkeypatch.delenv("QWEN_EMBEDDINGS_URL", raising=False)


def capture(client, **fields):
    data = {"id": str(uuid4()), "title": "Technical source", "kind": "text", "passage": PASSAGE, **fields}
    response = client.post("/sources", json=data)
    assert response.status_code == 202, response.text
    return response.json()["status_url"], data


def process(expected):
    with import_worker.worker_connection() as db:
        for _ in range(expected):
            assert import_worker.process_one(db)


def expire(path):
    with import_worker.worker_connection() as db:
        db.execute("UPDATE import_jobs SET available_at=now() WHERE source_id=%s", (path.split("/")[-1],))


def ai(client, choice):
    response = client.put("/me", json={"budget": 10, "timezone": "UTC", "ai_processing": choice})
    response.raise_for_status()
    assert response.json()["ai_processing"] is choice


def test_durable_capture_restart_progress_replay_and_owner_isolation():
    client, _, _ = learner()
    other, _, _ = learner()
    path, body = capture(client)
    with ThreadPoolExecutor() as pool:
        responses = list(pool.map(lambda _: client.post("/sources", json={**body, "id": str(uuid4())}), range(2)))
    assert all(result.status_code == 202 and result.json()["status_url"] == path for result in responses)
    assert client.post("/sources", json={**body, "passage": "Different text"}).status_code == 409

    with import_worker.worker_connection() as db:
        crashed = import_worker.claim(db)
        assert str(crashed["source_id"]) == path.split("/")[-1]
    assert client.get(path + "/status").json()["status"] == "running"
    expire(path)
    process(1)
    stage = client.get(path).json()
    assert stage["job"]["stage"] == "embed"
    assert stage["chunks"][0]["passage"] == PASSAGE
    process(1)
    assert client.get(path).json()["job"]["status"] == "ready"

    me = client.get("/me").json()["id"]
    response = client.get(path + "/events", params={"expected_owner": me}, headers={"Last-Event-ID": "2"})
    assert response.status_code == 200
    assert "id: 2\n" not in response.text and "id: 3\n" in response.text and "id: 6\n" in response.text
    assert other.get(path).status_code == 404
    assert other.post(path + "/status?action=cancel").status_code == 404
    other_id = other.get("/me").json()["id"]
    assert other.get(path + "/events", params={"expected_owner": other_id}).status_code == 404
    assert other.get("/search", params={"q": "inverted index"}).json()["items"] == []


def test_pdf_anchors_keyword_search_and_retry_after_unreadable_input():
    client, _, _ = learner()
    with pymupdf.open() as document:
        document.new_page()
        page = document.new_page()
        page.insert_text((50, 50), PASSAGE)
        original = document.tobytes()
    path, _ = capture(client, kind="pdf", filename="Indexes.pdf", content=base64.b64encode(original).decode())
    process(2)
    note = client.get(path).json()
    assert note["chunks"][0]["page"] == 2
    download = client.get(path + "/file")
    assert download.content == original
    assert download.headers["content-disposition"].startswith("attachment")
    result = client.get("/search", params={"q": "posting list", "kind": "pdf"}).json()
    assert result["mode"] == "keyword" and result["items"][0]["page"] == 2
    assert client.get("/search", params={"q": "posting list", "kind": "url"}).json()["items"] == []

    bad, _ = capture(client, kind="pdf", filename="Broken.pdf", content=base64.b64encode(b"%PDF-invalid").decode())
    process(1)
    assert client.get(bad + "/status").json()["status"] == "failed"
    assert "Paste the relevant text" in client.get(bad + "/status").json()["message"]
    assert client.post(bad + "/status?action=retry").json()["status"] == "queued"
    assert client.post(bad + "/status?action=cancel").json()["status"] == "cancelled"


def test_hybrid_search_returns_a_paraphrase_and_keeps_keyword_fallback(monkeypatch):
    client, _, _ = learner()
    path, _ = capture(client)
    vector = str([1.0] + [0.0] * (DIMENSIONS - 1))
    monkeypatch.setattr(import_worker, "embed", lambda texts, **_: [vector] * len(texts))
    process(2)
    monkeypatch.setattr(retrieval, "embed", lambda *_args, **_kwargs: [vector])
    answer = client.get("/search", params={"q": "Where do I find the matching records for a word?"}).json()
    assert answer["mode"] == "hybrid" and answer["items"][0]["id"] == path.split("/")[-1]

    def unavailable(*_args, **_kwargs):
        raise retrieval.EmbeddingUnavailable

    monkeypatch.setattr(retrieval, "embed", unavailable)
    answer = client.get("/search", params={"q": "posting list"}).json()
    assert answer["mode"] == "keyword" and answer["items"][0]["id"] == path.split("/")[-1]


def test_grok_checkpoint_citations_and_human_admission(monkeypatch):
    client, _, _ = learner()
    ai(client, True)
    path, _ = capture(client, generate=True)
    process(2)
    calls = []
    monkeypatch.setattr(import_worker, "grok_model", lambda: ("test-model", "test-key"))

    def provider(inputs, model, _secret):
        calls.append(inputs)
        return {"model": model, "pipeline": PIPELINE, "proposals": {"questions": [
            Proposal(ordinal=0, prompt=QUESTION, quote=PASSAGE).model_dump(),
            Proposal(ordinal=0, prompt="An unsupported question", quote="Invented evidence").model_dump(),
            Proposal(ordinal=99, prompt="An unavailable passage", quote=PASSAGE).model_dump(),
        ]}}

    monkeypatch.setattr(import_worker, "propose", provider)
    with monkeypatch.context() as pause:
        def crash(*_):
            raise SystemExit("worker stopped before committing candidates")

        pause.setattr(import_worker, "save_extracted", crash)
        with pytest.raises(SystemExit):
            process(1)
    expire(path)
    process(1)
    assert len(calls) == 1
    [candidate] = client.get(path).json()["candidates"]
    assert candidate["origin"] == "grok" and candidate["model"] == "test-model"
    assert candidate["quote_start"] == 0 and candidate["quote_end"] == len(PASSAGE)
    assert client.get("/revision/plan").json()["due_count"] == 0

    choice = {"candidate_id": candidate["id"], "version": 1, "decision": "approved",
              "prompt": "What data does a posting list contain?", "reference": "document identifiers"}
    assert client.post(path + "/decisions", json={**choice, "reference": "Unsupported"}).status_code == 422
    approved = client.post(path + "/decisions", json=choice)
    assert approved.status_code == 200, approved.text
    assert client.post(path + "/decisions", json=choice).json() == approved.json()
    assert client.post(path + "/decisions", json={**choice, "decision": "rejected"}).status_code == 409
    plan = client.get("/revision/plan").json()
    assert plan["due_count"] == 1 and plan["items"][0]["id"] == candidate["id"]

    session_id = client.post("/sessions", json={"key": str(uuid4())}).json()["id"]
    session_path = "/sessions/" + session_id
    session = client.get(session_path).json()
    assert session["question"]["passage"] is None and session["question"]["source_id"] is None
    client.patch(session_path + "/draft", json={
        "cursor": 0, "version": session["version"], "action": "reveal", "answer": "Document identifiers."
    }).raise_for_status()
    question = client.get(session_path).json()["question"]
    assert question["reference"] == "document identifiers" and question["passage"] == PASSAGE
    assert question["source_id"] == path.split("/")[-1] and question["ordinal"] == 0


def test_revoked_generation_can_be_replaced_with_manual_candidates(monkeypatch):
    client, _, _ = learner()
    data = {"id": str(uuid4()), "kind": "text", "title": "No consent", "passage": PASSAGE, "generate": True}
    assert client.post("/sources", json=data).status_code == 422
    ai(client, True)
    path, receipt = capture(client, generate=True)
    process(2)
    ai(client, False)
    ai(client, True)

    def blocked(*_):
        pytest.fail("Previously revoked consent must not call Grok")

    monkeypatch.setattr(import_worker, "grok_model", blocked)
    process(1)
    source = client.get(path).json()
    assert source["job"]["status"] == "ready" and source["candidates"] == []
    candidate = {"id": str(uuid4()), "ordinal": 0, "prompt": QUESTION, "quote": PASSAGE}
    saved = client.post(path + "/candidates", json=candidate)
    assert saved.status_code == 201, saved.text
    assert client.post(path + "/candidates", json=candidate).json() == saved.json()
    choice = {"candidate_id": candidate["id"], "version": 1, "decision": "rejected"}
    assert client.post(path + "/decisions", json=choice).json()["decision"] == "rejected"
    assert client.get("/revision/plan").json()["due_count"] == 0
    assert client.post("/sources", json=receipt).json()["status_url"] == path
    again = client.post("/sources", json={**receipt, "id": str(uuid4())})
    assert again.status_code == 202 and again.json()["status_url"] != path
    client.post(again.json()["status_url"] + "/status?action=cancel").raise_for_status()


def test_web_import_restricts_destinations_and_keeps_the_redirected_location(monkeypatch):
    client, _, _ = learner()
    with pytest.raises(ImportFailure):
        web_address("file:///document.txt")
    with pytest.raises(ImportFailure):
        public_socket("127.0.0.1", 80, 0.1)

    dialed = Mock()
    with monkeypatch.context() as network:
        network.setattr(socket, "socket", lambda *_: dialed)
        assert public_socket("1.1.1.1", 443, 0.1) is dialed
        dialed.connect.assert_called_once_with(("1.1.1.1", 443))

    def public_page(url):
        assert url == "https://example.org/indexes"
        return PASSAGE, "https://example.org/guides/indexes", b"<html>original response</html>"

    monkeypatch.setattr(import_worker, "fetch_page", public_page)
    path, _ = capture(client, kind="url", url="https://example.org/indexes#example")
    process(2)
    note = client.get(path).json()
    assert note["location"] == "https://example.org/indexes"
    assert note["final_url"] == "https://example.org/guides/indexes"
    assert note["chunks"][0]["passage"] == PASSAGE


def test_indexing_resumes_at_first_unfinished_batch(monkeypatch):
    client, _, _ = learner()
    text = "\n".join(f"Record {i:03d} " + "Database pages hold index keys. " * 12 for i in range(25))
    path, _ = capture(client, passage=text)
    process(1)
    passages = [chunk["passage"] for chunk in client.get(path).json()["chunks"]]
    batch_size = import_worker.INDEX_BATCH_SIZE
    assert len(passages) > batch_size * 2

    vector = str([1.0] + [0.0] * (DIMENSIONS - 1))
    attempted = []

    def embed_batch(texts, *, timeout):
        attempted.append(list(texts))
        assert timeout > 12
        assert len(texts) <= batch_size
        if len(attempted) == 2:
            raise import_worker.EmbeddingUnavailable
        return [vector] * len(texts)

    monkeypatch.setattr(import_worker, "embed", embed_batch)
    process(2)
    status = client.get(path + "/status").json()
    assert status["stage"] == "embed" and status["status"] == "queued"
    assert "Semantic indexing is unavailable" in status["message"]
    expire(path)
    process((len(passages) + batch_size - 1) // batch_size - 1)
    assert client.get(path + "/status").json()["status"] == "ready"
    assert attempted[0] == passages[:batch_size]
    assert attempted[1] == attempted[2] == passages[batch_size:batch_size * 2]
    assert [passage for batch in attempted[:1] + attempted[2:] for passage in batch] == passages
