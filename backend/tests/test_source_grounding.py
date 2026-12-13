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
    monkeypatch.setenv("LLM_PROVIDER", "xai")
    monkeypatch.setenv("XAI_API_KEY", "test-key")
    monkeypatch.setenv("GROK_MODEL", "test-model")
    ai(client, True)
    path, _ = capture(client, generate=True)
    process(2)
    calls = []

    def provider(inputs, config):
        calls.append(inputs)
        return {"model": config.model, "pipeline": PIPELINE, "proposals": {"questions": [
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
    monkeypatch.setenv("LLM_PROVIDER", "xai")
    monkeypatch.setenv("XAI_API_KEY", "test-key")
    monkeypatch.setenv("GROK_MODEL", "test-model")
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

    monkeypatch.setattr(import_worker, "propose", blocked)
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
    source = client.get(path).json()
    passages = [source["title"] + "\n\n" + chunk["passage"] for chunk in source["chunks"]]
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


def test_ingested_contexts_keep_product_rationales_separate_before_approval():
    client, _, _ = learner()
    other, _, _ = learner()
    # Synthetic study passages, not descriptions of the products' production systems.
    wa = "WhatsApp uses WebSockets to push receipts because polling wakes the phone. Clients must reconnect."
    slack = "Slack uses web sockets to stream workspace events so that dashboards update."
    first, _ = capture(client, title="Messaging notes", passage="📚 Architecture. " + wa)
    second, _ = capture(client, title="Workspace notes", passage=slack + " WebSocketish is a placeholder.")
    process(4)
    path = "/graph/contexts?technology=WebSocket"
    rows = client.get(path).raise_for_status().json()["items"]
    assert len(rows) == 2
    by_product = {r["product"]: r for r in rows}
    assert by_product["WhatsApp"]["quote"] == wa
    assert by_product["Slack"]["quote"] == slack
    for row in rows:
        chunk = client.get("/sources/" + row["source_id"]).json()["chunks"][row["ordinal"]]
        assert chunk["passage"][row["quote_start"]:row["quote_end"]] == row["quote"]
        assert all(point["text"] in row["quote"] for point in row["points"])
    assert [p["label"] for p in by_product["WhatsApp"]["points"]] == ["Source statement", "Rationale", "Constraint"]
    assert {p["label"] for p in by_product["Slack"]["points"]} == {"Source statement", "Rationale"}
    assert client.get("/graph/technologies").json() == [{"technology": "WebSocket", "sources": 2, "mentions": 2}]
    assert client.get("/revision/plan").json()["due_count"] == 0
    assert other.get(path).json()["items"] == []
    assert {first, second} == {"/sources/" + row["source_id"] for row in rows}


def test_capture_schedules_local_contexts_once_and_handles_two_products_in_one_chunk():
    client, _, _ = learner()
    passage = ("WhatsApp uses WebSocket to deliver receipts, whereas Slack uses WebSockets to push workspace events. "
               "Kafka. Acme uses Azure Service Bus to deliver orders. "
               "ExampleCo uses a service bus to distribute invoices.")
    data = {"id": str(uuid4()), "kind": "note", "passage": passage, "title": "Systems", "schedule_contexts": True}
    for _ in range(2):
        assert client.post("/sources", json=data).raise_for_status().json()["passage_cards"] == 4
    assert client.post("/sources", json={**data, "schedule_contexts": False}).status_code == 409
    techs = {r["technology"]: r["mentions"] for r in client.get("/graph/technologies").json()}
    assert techs == {"WebSocket": 2, "Kafka": 1, "Azure Service Bus": 1, "Service Bus": 1}
    rows = client.get("/graph/contexts?technology=WebSocket").json()["items"]
    assert [r["product"] for r in rows] == ["WhatsApp", "Slack"]
    assert all("Slack" not in r["quote"] or "WhatsApp" not in r["quote"] for r in rows)
    edges = client.get("/connections?decision=approved").json()["items"]
    assert not edges  # Two delivery examples alone do not establish a different design choice.
    assert client.get("/revision/plan").json()["due_count"] == 4

    path, _ = capture(client, title="Orders", passage="Acme uses Kafka to replay order events.", schedule_contexts=True)
    process(2)
    assert client.get(path).raise_for_status().json()["passage_cards"] == 1
    assert client.get("/revision/plan").json()["due_count"] == 5


def test_note_passages_favor_paragraph_boundaries_and_keep_exact_offsets():
    client, _, _ = learner()
    first = "Architecture. " + "📚 The record carries an identifier. " * 34 + "\r\n\r\n"
    text = first + ("The second section explains lookup. " * 30).rstrip()
    note = client.post("/sources", json={"id": str(uuid4()), "title": "Notes", "passage": text})
    source = client.get("/sources/" + note.raise_for_status().json()["id"]).raise_for_status().json()
    assert source["passage"] == text
    assert source["job"]["passages"] == 2
    assert source["chunks"][0]["passage"] == first
    for ordinal, chunk in enumerate(source["chunks"]):
        assert (chunk["ordinal"], chunk["page"]) == (ordinal, 1)
        assert chunk["passage"] == text[chunk["start_offset"]:chunk["end_offset"]]
        assert len(chunk["passage"]) <= 1800


def test_ingestion_schedules_only_supported_definition_when_no_technology_matches():
    client, _, _ = learner()
    quote = "A Bloom filter is a probabilistic data structure that can rule out membership."
    data = {"id": str(uuid4()), "title": "Membership", "passage": quote, "schedule_contexts": True}
    for _ in range(2):
        source = client.post("/sources", json=data).raise_for_status().json()
        assert source["passage_cards"] == 1
        assert source["chunks"][0]["passage"] == quote
    for passage in ("Bloom filters.", "It is a useful structure for filtering some values."):
        saved = client.post("/sources", json={**data, "id": str(uuid4()), "passage": passage})
        assert saved.raise_for_status().json()["passage_cards"] == 0
    path, _ = capture(client, title="Membership", passage=quote, schedule_contexts=True)
    process(1)
    imported = client.get(path).raise_for_status().json()
    assert imported["job"]["stage"] == "embed"
    assert imported["passage_cards"] == 1
    assert imported["chunks"][0]["passage"] == quote
    process(1)


def test_background_reindex_recovers_a_keyword_only_note_without_replaying_extraction(monkeypatch):
    client, _, _ = learner()
    data = {"id": str(uuid4()), "kind": "note", "title": "Delivery", "passage": "Kafka stores order events."}
    client.post("/sources", json=data).raise_for_status()
    owner = client.get("/me").json()["id"]
    with import_worker.worker_connection() as db, db.transaction():
        import_worker.scope(db, owner)
        db.execute("UPDATE import_jobs SET available_at='1970-01-01' WHERE owner=%s AND source_id=%s", (owner, data["id"]))
    monkeypatch.setenv("QWEN_EMBEDDINGS_URL", "http://unused")
    vector = str([1.] + [0.] * (DIMENSIONS - 1))
    calls = []
    def local(texts, **kwargs):
        calls.extend(texts)
        return [vector] * len(texts)
    monkeypatch.setattr(import_worker, "embed", local)
    monkeypatch.setattr(import_worker, "extract", lambda *_: pytest.fail("reindex called extraction"))
    process(1)
    assert calls == [data["title"] + "\n\n" + data["passage"]]
    with import_worker.worker_connection() as db, db.transaction():
        import_worker.scope(db, owner)
        row = db.execute("""SELECT vector_dims(c.embedding) AS dims,j.indexed_version,c.embedding_version,j.status
            FROM source_chunks c JOIN import_jobs j USING(owner,source_id) WHERE c.owner=%s AND c.source_id=%s""",
            (owner, data["id"])).fetchone()
    assert row == {"dims": DIMENSIONS, "indexed_version": retrieval.VERSION,
                   "embedding_version": retrieval.VERSION, "status": "ready"}


def test_cosine_ranks_direction_and_filters_old_versions(monkeypatch):
    client, _, _ = learner()
    unit = [1.] + [0.] * (DIMENSIONS - 1)
    vectors = {name: str(coords + [0.] * (DIMENSIONS - 2)) for name, coords in (
        ("nearest", [0.8, 0.6]), ("orthogonal", [0., 1.]), ("opposite", [-1., 0.]))}
    monkeypatch.setattr(import_worker, "embed", lambda texts, **_: [vectors[t.split("\n")[0]] for t in texts])
    for title in vectors:
        capture(client, title=title)
        process(2)
    monkeypatch.setattr(retrieval, "embed", lambda *_args, **_kwargs: [str(unit)])
    for threshold in (1000, 0):
        monkeypatch.setattr(retrieval, "EXACT_CHUNKS", threshold)
        assert [r["title"] for r in client.get("/search?q=unmatchedword").json()["items"]] == list(vectors)
    owner = client.get("/me").json()["id"]
    with import_worker.worker_connection() as db, db.transaction():
        import_worker.scope(db, owner)
        db.execute("""UPDATE source_chunks c SET embedding_version='old' FROM sources s
            WHERE (c.owner,c.source_id)=(s.owner,s.id) AND s.owner=%s AND s.title='nearest'""", (owner,))
    assert [r["title"] for r in client.get("/search?q=unmatchedword").json()["items"]] == ["orthogonal", "opposite"]


def test_model_outage_keeps_ready_evidence_and_reports_missing_vectors(monkeypatch):
    client, _, _ = learner()
    path, _ = capture(client, passage="Kafka stores events because consumers need replay.", schedule_contexts=True)
    process(1)
    def offline(*_args, **_kwargs):
        raise import_worker.EmbeddingUnavailable
    monkeypatch.setattr(import_worker, "embed", offline)
    for _ in range(import_worker.MAX_ATTEMPTS):
        expire(path)
        process(1)
    status = client.get(path + "/status").json()
    assert (status["stage"], status["status"], status["passages"], status["indexed_passages"]) == ("done", "ready", 1, 0)
    assert "retry in the background" in status["message"]
    assert client.get("/graph/contexts?technology=Kafka").json()["items"][0]["quote"].startswith("Kafka stores")
    assert client.get("/revision/plan").json()["due_count"] == 1


@pytest.mark.parametrize("coords", [[0.] * DIMENSIONS, [2.] + [0.] * (DIMENSIONS - 1),
                                    [float("nan")] + [0.] * (DIMENSIONS - 1), [True] + [0.] * (DIMENSIONS - 1), [1.]])
def test_bad_embedding_responses_are_retryable(monkeypatch, coords):
    from backend import embeddings
    from unittest.mock import MagicMock
    service = MagicMock()
    service.__enter__.return_value.post.return_value.json.return_value = {"version": embeddings.VERSION, "vectors": [coords]}
    monkeypatch.setenv("QWEN_EMBEDDINGS_URL", "http://unused")
    monkeypatch.setattr(embeddings.httpx, "Client", lambda **_: service)
    with pytest.raises(embeddings.EmbeddingUnavailable):
        embeddings.embed(["evidence"])
