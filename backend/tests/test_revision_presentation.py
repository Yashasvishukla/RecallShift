import json
from uuid import uuid4

import httpx

from backend import extraction, import_worker, revision
from backend.embeddings import DIMENSIONS, VERSION
from backend.tests.test_daily_practice import attempt, change, learner, session
from backend.tests.test_source_grounding import database


def save_note(client, title, passage, prompt=None):
    source_id = str(uuid4())
    client.post("/sources", json={"id": source_id, "title": title, "passage": passage}).raise_for_status()
    if prompt:
        client.post(f"/sources/{source_id}/decisions", json={
            "version": 1, "decision": "approved", "prompt": prompt, "reference": passage,
        }).raise_for_status()
    return source_id


def test_examples_are_revealed_on_request_and_bound_to_source_excerpts(monkeypatch):
    monkeypatch.setenv("GROK_MODEL", "test-model")
    monkeypatch.setenv("XAI_API_KEY", "test-key")
    client, _, _ = learner()
    other, _, _ = learner()
    quote = "Fleet uses WebSockets to stream updates because dispatchers need live state. Clients must reconnect."
    graph_quote = "Warehouse uses WebSockets to stream inventory counts."
    vector_quote = "A dropped connection also requires resynchronizing missed events."
    save_note(client, "Fleet", quote, prompt="How does Fleet stream updates?")
    graph_id = save_note(client, "Warehouse", graph_quote)
    vector_id = save_note(client, "Recovery", vector_quote)
    save_note(other, "Other learner", "WebSockets carry another learner's private data.")

    vector = str([1.] + [0.] * (DIMENSIONS - 1))
    monkeypatch.setattr(revision, "embed", lambda *_args, **_kwargs: [vector])
    me = client.get("/me").json()
    with import_worker.worker_connection() as db, db.transaction():
        import_worker.scope(db, me["id"])
        db.execute("""UPDATE source_chunks SET embedding=%s::vector,embedding_version=%s
            WHERE owner=%s AND source_id=%s""", (vector, VERSION, me["id"], vector_id))

    calls = []

    def provider(request):
        calls.append(request.url)
        payload = json.loads(request.content)
        data = json.loads(payload["input"][1]["content"])
        assert set(data) == {"question", "reference", "excerpts"}
        assert data["reference"] == quote
        assert {entry["quote"] for entry in data["excerpts"]} == {graph_quote, vector_quote}
        ids = {entry["quote"]: entry["excerpt"] for entry in data["excerpts"]}
        assert payload["store"] is False
        entries = [
            {"category": "limit", "excerpt": ids[vector_quote]},
            {"category": "example", "excerpt": ids[graph_quote]},
            {"category": "connection", "excerpt": ids[graph_quote]},
            {"category": "why", "excerpt": 999},
        ]
        return httpx.Response(200, json={"status": "completed", "model": "test-model", "output": [
            {"type": "message", "content": [{"type": "output_text", "text": json.dumps({"entries": entries})}]}
        ]})

    real_client = httpx.Client
    monkeypatch.setattr(extraction, "httpx", type("TestTransport", (), {
        "Client": staticmethod(lambda **kwargs: real_client(transport=httpx.MockTransport(provider), **kwargs)),
        "HTTPError": httpx.HTTPError, "HTTPStatusError": httpx.HTTPStatusError,
    }))
    path = session(client)
    endpoint = path + "/revision-examples"
    opened = client.get(path).json()
    assert not opened["question"]["can_load_examples"]
    assert client.post(endpoint, json={"cursor": 0, "version": opened["version"]}).status_code == 409
    revealed = change(client, path, "reveal", "WebSocket handles updates.")
    payload = {"cursor": 0, "version": revealed["version"]}
    assert not revealed["question"]["can_load_examples"]
    assert client.post(endpoint, json=payload).status_code == 403
    assert other.post(endpoint, json=payload).status_code == 404
    assert not calls
    preferences = {**{key: me[key] for key in ("budget", "timezone")}, "ai_processing": True}
    client.put("/me", json=preferences).raise_for_status()
    assert client.get(path).json()["question"]["can_load_examples"]
    assert client.post(endpoint, json={"cursor": 0, "version": opened["version"]}).status_code == 409
    result = client.post(endpoint, json=payload)
    result.raise_for_status()
    assert [(e["category"], e["source_id"], e["quote"]) for e in result.json()["entries"]] == [
        ("example", graph_id, graph_quote), ("limit", vector_id, vector_quote),
    ]
    assert len(calls) == 1

    def revoke(*_args):
        client.put("/me", json={**preferences, "ai_processing": False}).raise_for_status()
        return []

    monkeypatch.setattr(revision, "select_examples", revoke)
    assert client.post(endpoint, json=payload).status_code == 409
    assert not client.get(path).json()["question"]["can_load_examples"]
    assert client.get(path).json()["question"]["points"] == revealed["question"]["points"]
    review = {**attempt(revealed, "Good"), "recalled_points": [0, 1, 2]}
    client.post(path + "/attempts", json=review).raise_for_status()
