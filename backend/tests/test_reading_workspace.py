import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from uuid import uuid4

import httpx

from backend import import_worker, reading, source_graph
from backend.embeddings import DIMENSIONS, VERSION
from backend.tests.test_daily_practice import learner
from backend.tests.test_source_grounding import database, process


def save_note(client, title, text):
    source_id = str(uuid4())
    client.post("/sources", json={"id": source_id, "title": title, "passage": text}).raise_for_status()
    return "/sources/" + source_id


def test_url_only_capture_creates_a_digest_and_a_reading_queue_entry(monkeypatch):
    client, _, _ = learner()
    other, _, _ = learner()
    article = (
        "This feature is well established and works across many devices and browser versions. "
        "Browser clients use WebSockets to receive stock updates over a persistent connection. "
        "A slow consumer must limit its buffer because queued updates otherwise accumulate in memory. "
        "Clients must reconnect after an interruption before receiving new updates."
    )
    monkeypatch.setattr(import_worker, "fetch_page", lambda url: (
        article, url, b'<html><article><h1>Streaming from the browser</h1></article></html>',
    ))
    monkeypatch.setenv("QWEN_EMBEDDINGS_URL", "http://test-embeddings")
    vector = str([1.0] + [0.0] * (DIMENSIONS - 1))
    monkeypatch.setattr(import_worker, "embed", lambda texts, **_: [vector] * len(texts))
    payload = {"id": str(uuid4()), "kind": "url", "url": "https://example.org/streaming"}
    path = client.post("/sources", json=payload).raise_for_status().json()["status_url"]
    assert not client.get(path + "/digest").json()["overview"]
    assert not client.get("/reading/queue").json()["items"]
    process(1)
    result = client.get(path).raise_for_status().json()
    assert result["title"] == "Streaming from the browser"
    assert result["digest"]["overview"]["quote"] in article
    assert result["digest"]["overview"]["quote"].startswith("Browser clients")
    excerpts = [result["digest"]["overview"], *result["digest"]["highlights"]]
    assert any("limit its buffer" in item["quote"] for item in excerpts)
    assert result["passage_cards"] == 0
    assert not client.get("/reading/queue").json()["items"]
    assert result["digest"]["review"]["due_at"]
    assert other.get(path + "/digest").status_code == 404
    process(1)
    assert client.get(path + "/status").json()["indexed_passages"] == 1

    me = client.get("/me").json()
    client.put("/me", json={"budget": me["budget"], "timezone": "Asia/Kolkata"}).raise_for_status()
    with ThreadPoolExecutor(2) as pool:
        completions = list(pool.map(lambda _: client.post(path + "/reading-review").raise_for_status().json(), range(2)))
    assert completions[0] == completions[1]
    assert completions[0]["count"] == 1
    due_at = datetime.fromisoformat(completions[0]["due_at"])
    assert (due_at.hour, due_at.minute) == (12, 30)
    assert not client.get("/reading/queue").json()["items"]
    assert other.post(path + "/reading-review").status_code == 404


def set_vectors(client, paths, version=VERSION):
    owner = client.get("/me").json()["id"]
    with import_worker.worker_connection() as db, db.transaction():
        import_worker.scope(db, owner)
        for path in paths:
            db.execute("UPDATE source_chunks SET embedding=%s::vector,embedding_version=%s WHERE owner=%s AND source_id=%s",
                       (str([1] + [0] * (DIMENSIONS - 1)), version, owner, path.split("/")[-1]))


def test_graph_rejects_generic_similarity_and_links_concepts_found_in_both_documents():
    client, _, _ = learner()
    other, _, _ = learner()
    focus = save_note(client, "Model Context Protocol and capability negotiation",
                      "The Model Context Protocol lets a client exchange capabilities with a server. "
                      "Capability negotiation determines which resources and tools can be accessed.")
    related = save_note(client, "Model Context Protocol client implementation",
                        "During a Model Context Protocol handshake, the client and server exchange capabilities.")
    unrelated = save_note(client, "Nanojets in coronal loops",
                          "Solar nanojets release energy when magnetic fields reconnect in coronal loops. "
                          "This model uses data to determine which process dominates the system.")
    private = save_note(other, "Model Context Protocol server", "The Model Context Protocol uses capability negotiation.")
    set_vectors(client, [focus, related, unrelated])
    graph = client.get(focus + "/graph").raise_for_status().json()
    assert [edge["source"]["id"] for edge in graph["connections"]] == [related.split("/")[-1]]
    topic = graph["connections"][0]
    assert "model context protocol" in topic["topic"].lower()
    assert "handshake" in topic["evidence"]["related"]["quote"]
    assert topic["similarity"] == 1
    for excerpt in topic["evidence"].values():
        assert excerpt["quote"] in excerpt["context"]
        assert excerpt["before"] + excerpt["match"] + excerpt["after"] == excerpt["quote"]
    set_vectors(client, [related], version="retired-model")
    topic = client.get(focus + "/graph").raise_for_status().json()["connections"][0]
    assert topic["similarity"] is None
    assert other.get(focus + "/graph").status_code == 404
    assert client.get(private + "/graph").status_code == 404


def test_repeated_boilerplate_cannot_be_the_concept_link():
    left = source_graph.segment([
        {"ordinal": 0, "passage": "The interface is designed to support plugins and manage capabilities."},
        {"ordinal": 1, "passage": "The transport is designed to deliver requests between hosts."},
    ])
    right = source_graph.segment([
        {"ordinal": 0, "passage": "The telescope is designed to resolve faint coronal jets."},
        {"ordinal": 1, "passage": "The camera is designed to capture features around sunspots."},
    ])
    assert source_graph.verify_relation(
        source_graph.Signals("Model Context Protocol"), source_graph.Signals("Solar nanojets"),
        left, right, Counter(), 2,
    ) is None


def test_vector_alignment_requires_the_passages_that_support_the_link():
    left = source_graph.segment([
        {"ordinal": 0, "passage": "Speculative decoding uses draft tokens to speed up generation."},
        {"ordinal": 1, "passage": "Training data may include material from different domains."},
    ])
    rows = [
        {"ordinal": 0, "passage": "Speculative decoding verifies draft tokens in a single generation step.",
         "similarities": {"0": 0.65}},
        {"ordinal": 1, "passage": "Training data may be sampled from multiple domains.", "similarities": {"1": 0.99}},
    ]
    args = (source_graph.Signals("Speculative decoding"), source_graph.Signals("Speeding up model inference"), left)
    assert source_graph.verify_relation(*args, source_graph.segment(rows), Counter(), 2) is None
    rows[0]["similarities"]["0"] = 0.88
    relation = source_graph.verify_relation(*args, source_graph.segment(rows), Counter(), 2)
    assert relation is not None
    assert relation["similarity"] == 0.88
    assert relation["evidence"]["related"]["ordinal"] == 0


def test_same_word_in_both_titles_does_not_make_a_shared_concept():
    left = source_graph.segment([
        {"ordinal": 0, "passage": "Python is a programming language that runs bytecode through an interpreter."},
    ])
    right = source_graph.segment([
        {"ordinal": 0, "passage": "Python is a constrictor that swallows its prey whole.",
         "similarities": {"0": 0.99}},
    ])
    title = source_graph.Signals("Python")
    assert source_graph.verify_relation(title, title, left, right, Counter(), 2) is None


def test_graph_excerpt_keeps_contiguous_words_and_centers_long_quotes_on_topic():
    text = ("The notes introduce several approaches. " + "spacing " * 75 +
            "snapshot isolation requires writable transactions to guard against write skew. "
            "Other details follow. Snapshot isolation is an alternative to serializable isolation.")
    excerpt = source_graph.evidence_excerpt({"ordinal": 0, "passage": text}, ("snapshot", "isolation"))
    assert excerpt["quote"] in text
    assert excerpt["match"].lower() == "snapshot isolation"
    assert excerpt["aspect"] == "Definition"
    long_line = "padding " * 90 + "snapshot isolation requires careful treatment of write skew"
    cropped = source_graph.evidence_excerpt({"ordinal": 0, "passage": long_line}, ("snapshot", "isolation"))
    assert cropped["leading_cut"]
    assert not cropped["trailing_cut"]
    assert len(cropped["quote"]) <= source_graph.QUOTE_LIMIT
    assert cropped["quote"] in long_line and "snapshot isolation" in cropped["quote"]
    condition = "If concurrent writes can conflict, snapshot isolation requires explicit protection against write skew."
    assert source_graph.evidence_excerpt({"ordinal": 0, "passage": condition}, ("snapshot", "isolation"))["aspect"] == "Condition"


def test_calendar_automatic_slots_move_replay_and_dst():
    client, _, _ = learner()
    other, _, _ = learner()
    zone = ZoneInfo("America/New_York")
    client.put("/me", json={"budget": 3, "timezone": zone.key, "review_time": "23:30"}).raise_for_status()
    first = save_note(client, "First source", "A durable review is scheduled when the digest becomes available.")
    second = save_note(client, "Second source", "The next article receives a different automatic calendar slot.")
    initial = [client.get(path + "/digest").json()["review"] for path in (first, second)]
    due = [datetime.fromisoformat(row["due_at"]) for row in initial]
    assert due[1] - due[0] == timedelta(minutes=15)
    endpoint = "/reading/calendar/" + first.split("/")[-1]
    current = initial[0]["version"]
    nonexistent = {"version": current, "starts_local": "2026-03-08T02:30"}
    assert client.patch(endpoint, json=nonexistent).status_code == 422
    today = datetime.now(zone).date()
    new_time = today.isoformat() + "T00:15"
    request = {"version": current, "starts_local": new_time}
    assert other.patch(endpoint, json=request).status_code == 404
    result = client.patch(endpoint, json=request).raise_for_status().json()
    assert client.patch(endpoint, json=request).raise_for_status().json() == result
    found = client.get("/reading/calendar", params={"start": today.isoformat()}).raise_for_status().json()
    assert found["items"][0]["starts_local"] == new_time
    assert client.patch(endpoint, json={**request, "starts_local": today.isoformat() + "T00:30"}).status_code == 409
    assert client.post(first + "/reading-review", json={"version": current}).status_code == 409
    completed = client.post(first + "/reading-review", json={"version": result["version"]}).raise_for_status().json()
    assert client.post(first + "/reading-review", json={"version": result["version"]}).raise_for_status().json() == completed
    assert completed["count"] == 1


def test_grok_formats_once_and_exposes_only_citations_bound_to_the_source(monkeypatch):
    client, _, _ = learner()
    monkeypatch.setenv("GROK_MODEL", "test-model")
    monkeypatch.setenv("XAI_API_KEY", "test-secret")
    path = save_note(client, "Caching", "Short lifetimes limit how long cached data can remain stale.")
    calls = []

    def provider(_instructions, data, schema, *_args, **_kwargs):
        calls.append(data)
        return "test-model", schema.model_validate({
            "takeaway": {"text": "Short lifetimes limit staleness.", "evidence": [0]},
            "sections": [{"heading": "Reading the cache", "paragraphs": [],
                          "bullets": [{"text": "Discard this point.", "evidence": [123]}]}],
        })

    monkeypatch.setattr(reading, "structured_response", provider)
    endpoint = path + "/digest/grok"
    assert client.post(endpoint).status_code == 403
    client.put("/me", json={"budget": 10, "timezone": "UTC", "ai_processing": True}).raise_for_status()
    result = client.post(endpoint).raise_for_status().json()
    assert not result["sections"]
    assert result["takeaway"] == "Short lifetimes limit staleness."
    assert calls[0]["excerpts"][0]["quote"] == "Short lifetimes limit how long cached data can remain stale."
    assert client.post(endpoint).raise_for_status().json() == result
    assert client.get(path + "/digest").json()["revision"] == result
    assert len(calls) == 1
    client.put("/me", json={"budget": 10, "timezone": "UTC", "ai_processing": False}).raise_for_status()
    assert client.get(path + "/digest").json()["revision"] is None


def test_groq_uses_existing_key_and_requires_separate_consent(monkeypatch):
    from types import SimpleNamespace
    from backend import extraction

    client, _, _ = learner()
    secret = "gsk_example_not_an_xai_credential"
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.setenv("XAI_API_KEY", secret)
    monkeypatch.setenv("GROK_MODEL", "old-xai-model")
    path = save_note(client, "Caching", "Short lifetimes limit how long cached data can remain stale.")
    endpoint = path + "/digest/format"
    calls = []
    real_client = httpx.Client

    def provider(request):
        calls.append(request.url.path)
        assert request.url.host == "api.groq.com"
        assert request.headers["authorization"] == "Bearer " + secret
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "openai/gpt-oss-120b", "active": True}]})
        payload = json.loads(request.content)
        assert payload["model"] == "openai/gpt-oss-120b"
        assert payload["response_format"]["json_schema"]["strict"] is True
        source = json.loads(payload["messages"][1]["content"])
        assert "cached data" in source["excerpts"][0]["quote"]
        return httpx.Response(200, json={"model": payload["model"], "choices": [{
            "finish_reason": "stop", "message": {"content": json.dumps({
                "takeaway": {"text": "Short lifetimes limit cache staleness.", "evidence": [0]},
                "sections": [{"heading": "Freshness", "paragraphs": [],
                              "bullets": [{"text": "Cached data can remain stale until expiry.", "evidence": [0]}]}],
            })},
        }]})

    transport = httpx.MockTransport(provider)
    monkeypatch.setattr(extraction, "httpx", SimpleNamespace(
        Client=lambda **kwargs: real_client(transport=transport, **kwargs),
        get=lambda url, **kw: real_client(transport=transport).get(url, headers=kw["headers"]),
        HTTPError=httpx.HTTPError, HTTPStatusError=httpx.HTTPStatusError,
    ))
    settings = {"budget": 10, "timezone": "UTC", "ai_processing": True}
    client.put("/me", json=settings).raise_for_status()
    assert client.get(path + "/digest").json()["can_format"] is False
    assert client.post(endpoint).status_code == 403
    assert not calls

    status = client.get("/reading/formatter-status").raise_for_status().json()
    assert status["ok"] and status["provider"] == "groq"
    assert secret not in status["message"]
    client.put("/me", json={**settings, "brief_provider": "groq"}).raise_for_status()
    result = client.post(endpoint).raise_for_status().json()
    assert result["provider"] == "groq"
    assert result["sections"][0]["heading"] == "Freshness"
    assert client.post(endpoint).raise_for_status().json() == result
    assert calls == ["/openai/v1/models", "/openai/v1/chat/completions"]

    client.put("/me", json={**settings, "brief_provider": "xai"}).raise_for_status()
    assert client.get(path + "/digest").json()["revision"] is None
    assert client.post(endpoint).status_code == 403
    assert len(calls) == 2
