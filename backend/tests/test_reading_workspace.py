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
    graph = client.get(focus + "/graph/topics").raise_for_status().json()
    assert [edge["source"]["id"] for edge in graph["connections"]] == [related.split("/")[-1]]
    topic = graph["connections"][0]
    assert "model context protocol" in topic["topic"].lower()
    assert "handshake" in topic["evidence"]["related"]["quote"]
    assert topic["similarity"] == 1
    for excerpt in topic["evidence"].values():
        assert excerpt["quote"] in excerpt["context"]
        assert excerpt["before"] + excerpt["match"] + excerpt["after"] == excerpt["quote"]
    set_vectors(client, [related], version="retired-model")
    topic = client.get(focus + "/graph/topics").raise_for_status().json()["connections"][0]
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


def test_graph_ignores_shared_publisher_headings_and_compares_actual_uses():
    titles = [source_graph.Signals(f"Design {name} | Hello Interview System Design in a Hurry")
              for name in ("a Messaging App Like WhatsApp", "a Ticket Booking Site Like Ticketmaster")]
    heading = "High-Level Design\n"
    def relation(left, right):
        passages = [source_graph.segment([{"ordinal": 0, "passage": heading + text}]) for text in (left, right)]
        return source_graph.verify_relation(*titles, *passages, Counter(), 2)
    assert relation("Messages reach online recipients.", "Tickets expire after ten minutes.") is None
    copied = "The general design must meet the requirements of the system."
    assert relation(copied, copied.upper()) is None
    first = "The chat service uses Redis to cache presence."
    second = "The booking service uses Redis to expire seat holds."
    edge = relation(first, second)
    assert edge["topic"] == "Redis"
    assert [edge["evidence"][side]["quote"] for side in ("focus", "related")] == [first, second]


def test_recall_cue_hides_the_explanation_and_preserves_the_qualifier():
    quote = "Clients must limit the buffer because queued updates can exhaust memory."
    card = reading.recall_card([{"quote": quote}], 0)
    assert card == {"cue": "Clients must limit the buffer", "question": "What reason does the source give?",
                    "answer": quote}
    fallback = reading.recall_card([{"quote": "The queue holds ten updates."}], 4)
    assert not fallback["cue"] and fallback["answer"] == "The queue holds ten updates."
    assert reading.recall_card([], 0) is None


def test_graph_connects_explicit_subjects_even_when_titles_differ():
    client, _, _ = learner()
    focus = save_note(client, "Isolation levels", "Snapshot isolation is a technique for reading consistent versions.")
    related = save_note(client, "Database anomalies", "Snapshot isolation requires additional protection against write skew.")
    edge, = client.get(focus + "/graph/topics").raise_for_status().json()["connections"]
    assert edge["source"]["id"] == related.split("/")[-1]
    assert edge["topic"].lower() == "snapshot isolation"
    assert [edge["evidence"][side]["aspect"] for side in ("focus", "related")] == ["Definition", "Condition"]
    assert edge["evidence"]["related"]["detail"] == {"label": "Requirement", "text": "additional protection against write skew."}


def test_delivery_comparison_requires_a_stated_mechanism_and_operation():
    client, _, _ = learner()
    first = save_note(client, "Group messaging", "The service sends messages to participants via WebSocket connections.")
    second = save_note(client, "Seat reservations",
                       "SSE is sufficient because position updates travel only from the server to the client.")
    generic = save_note(client, "Response handling", "The server returns a success response to the client.")
    set_vectors(client, [first, second, generic])
    edge, = client.get(first + "/graph").raise_for_status().json()["connections"]
    assert edge["source"]["id"] == second.split("/")[-1]
    point, = edge["comparisons"][0]["points"]
    assert (edge["topic"], point["facet"]) == ("Client updates", "Delivery method")
    assert "WebSocket" in point["evidence"]["focus"]["detail"]
    assert "SSE" in point["evidence"]["related"]["detail"]


def test_ingested_comparisons_align_choices_and_cite_each_side():
    client, _, _ = learner()
    other, _, _ = learner()
    text = ("Présence metadata. Redis stores online sessions in a hash. "
            "It retrieves sessions by key. Each key expires after 60 seconds.")
    path = client.post("/sources", json={"kind": "text", "title": "Chat presence", "id": str(uuid4()),
                                         "passage": text}).raise_for_status().json()["status_url"]
    process(1)
    second = save_note(client, "Reservation queue", "Redis stores seat holds in a sorted set. "
                       "It retrieves holds with a range scan. Each key expires after 5 minutes.")
    save_note(client, "Stack inventory", "The stack includes Redis, Kafka and PostgreSQL.")
    save_note(client, "Unselected alternative", "We could use Redis to store seat holds in a sorted set.")
    save_note(other, "Private queue", "Redis stores offers in a list.")
    response = client.get(path + "/graph").raise_for_status().json()
    edge, = response["connections"]
    assert edge["source"]["id"] == second.split("/")[-1]
    decision, = edge["comparisons"]
    assert decision["topic"] == "Redis"
    points = {p["facet"]: p["evidence"] for p in decision["points"]}
    assert {"Storage structure", "Access pattern", "TTL"} <= points.keys()
    assert "hash" in points["Storage structure"]["focus"]["detail"]
    assert "sorted set" in points["Storage structure"]["related"]["detail"]
    assert points["TTL"]["related"]["detail"] == "expires after 5 minutes"
    for pair in points.values():
        for e in pair.values():
            assert e["quote"] == e["context"][e["quote_start"]:e["quote_end"]]
            assert e["detail"] in e["quote"]
    assert other.get(path + "/graph").status_code == 404
    process(1)


def test_design_comparison_abstains_on_equivalence_ambiguity_and_wrong_subject():
    client, _, _ = learner()
    focus = save_note(client, "Sessions", "Redis keys expire after 1 minute.")
    others = [
        "Redis keys expire after 60 seconds.",
        "Redis keys expire after 5 minutes. Redis keys expire after 1 day.",
        "We document Redis. Kafka keys expire after 2 minutes.",
        "Redis is mentioned in the ticket where session keys expire after 10 minutes.",
        "We might use Redis with a TTL of 20 minutes.",
    ]
    paths = [save_note(client, "Sessions manual", body) for body in others]
    set_vectors(client, [focus, *paths])
    assert client.get(focus + "/graph").raise_for_status().json()["connections"] == []


def test_unlisted_component_and_source_defined_dimension_survive_reindexing():
    from backend.design_comparisons import index_design_facts
    client, _, _ = learner()
    prefix = "The telemetry workers use FluxRail to buffer measurements.\n"
    first = save_note(client, "Metrics", prefix + "Partition key: tenant_id")
    legacy_text = prefix + "Partition key: account_id"
    second = client.post("/sources", json={"id": str(uuid4()), "kind": "text", "title": "Audits",
                                           "passage": legacy_text}).raise_for_status().json()["status_url"]
    owner = client.get("/me").json()["id"]
    with import_worker.worker_connection() as db, db.transaction():
        import_worker.scope(db, owner)
        key = (owner, second.split("/")[-1])
        # A pre-migration parsed source has an immutable chunk and no design facts.
        db.execute("""INSERT INTO source_chunks(owner,source_id,ordinal,page,start_offset,end_offset,passage)
            VALUES (%s,%s,0,1,0,%s,%s)""", (*key, len(legacy_text), legacy_text))
        db.execute("""UPDATE import_jobs SET status='ready',stage='done',design_backfill=true
            WHERE owner=%s AND source_id=%s""", key)
    before = client.get(first + "/graph").json()
    assert before["indexing"] and before["connections"] == []
    process(1)
    result = client.get(first + "/graph").raise_for_status().json()
    assert not result["indexing"]
    edge, = result["connections"]
    decision, = edge["comparisons"]
    assert decision["topic"] == "FluxRail"
    targets = next(p["evidence"] for p in decision["points"] if p["facet"] == "Partition key")
    assert [targets[side]["detail"] for side in ("focus", "related")] == ["tenant_id", "account_id"]
    with import_worker.worker_connection() as db, db.transaction():
        import_worker.scope(db, owner)
        index_design_facts(db, key)
    assert client.get(first + "/graph").json() == result


def test_comparison_uses_late_passages_and_checks_websocket_routing():
    client, _, _ = learner()
    filler = "An introductory paragraph about this reading. " * 450 + "\n\n"
    first = save_note(client, "Direct messages", filler +
                      "The service uses WebSockets to send messages over per-user connections.")
    second = save_note(client, "Room updates", "The service uses web sockets to send messages over per-room channels.")
    # Near-identical introductions must not displace the evidence in the final passage.
    for index in range(7):
        save_note(client, f"Guide {index}", "WebSockets are available. An introductory paragraph about this reading.")
    edge, = client.get(first + "/graph").raise_for_status().json()["connections"]
    assert edge["source"]["id"] == second.split("/")[-1]
    point = next(p for p in edge["comparisons"][0]["points"] if p["facet"] == "Routing")
    assert point["evidence"]["focus"]["ordinal"] > 6
    assert point["evidence"]["focus"]["detail"] == "per-user connections"
    assert point["evidence"]["related"]["detail"] == "per-room channels"


def test_scope_and_field_values_in_implementation_notes():
    from backend.design_comparisons import extract_facts
    text = ("Redis\nStorage structure: hash\nAccess pattern: by key\nTTL: 5 minutes\n\n"
            "TTL: 2 days\nRedis stores profiles in a string, and MyCache expires after 25 minutes.")
    facts = list(extract_facts(text, 54, [(54, 59, "Redis")]))
    assert {(topic, facet, choice) for topic, facet, choice, *_ in facts} >= {
        ("Redis", "TTL", "300000"), ("Redis", "Storage structure", "hash"), ("Redis", "Access pattern", "key lookup"),
    }
    assert [choice for topic, facet, choice, *_ in facts if topic == "Redis" and facet == "TTL"] == ["300000"]
    assert all(detail in text[start-54:end-54] for _, _, _, detail, start, end in facts)
    for method in ("seekByKey()", "scanWindow()"):
        statement = f"FluxRail retrieves segments by calling {method}."
        assert ("FluxRail", "Read operation", method, method, 0, len(statement)) in list(
            extract_facts(statement, 0, []))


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
    moved = client.patch(endpoint, json={**request, "version": completed["version"]}).raise_for_status().json()
    retry = {"version": moved["version"], "revisit_tomorrow": True}
    tomorrow = client.post(first + "/reading-review", json=retry).raise_for_status().json()
    assert datetime.fromisoformat(tomorrow["due_at"]).astimezone(zone).date() == today + timedelta(days=1)
    assert client.post(first + "/reading-review", json=retry).json() == tomorrow


def test_grok_formats_once_and_exposes_only_citations_bound_to_the_source(monkeypatch):
    client, _, _ = learner()
    monkeypatch.setenv("GROK_MODEL", "test-model")
    monkeypatch.setenv("XAI_API_KEY", "test-secret")
    path = save_note(client, "Caching", "Short lifetimes limit how long cached data can remain stale.")
    calls = []

    def provider(_instructions, data, schema, *_args, **_kwargs):
        calls.append(data)
        return "test-model", schema.model_validate({
            "takeaway": 0,
            "sections": [{"heading": "Key details", "paragraphs": [],
                          "bullets": [0, 123, -1]}],
        })

    monkeypatch.setattr(reading, "structured_response", provider)
    endpoint = path + "/digest/grok"
    assert client.post(endpoint).status_code == 403
    client.put("/me", json={"budget": 10, "timezone": "UTC", "ai_processing": True}).raise_for_status()
    result = client.post(endpoint).raise_for_status().json()
    assert not result["sections"]
    assert result["takeaway"] == calls[0]["excerpts"][0]["quote"]
    assert result["evidence"] == [{"ordinal": 0, "quote": result["takeaway"]}]
    assert calls[0]["excerpts"][0]["quote"] == "Short lifetimes limit how long cached data can remain stale."
    assert client.post(endpoint).raise_for_status().json() == result
    assert client.get(path + "/digest").json()["revision"] == result
    assert len(calls) == 1
    client.put("/me", json={"budget": 10, "timezone": "UTC", "ai_processing": False}).raise_for_status()
    assert client.get(path + "/digest").json()["revision"] is None


def test_groq_uses_existing_key_and_requires_separate_consent(monkeypatch):
    from types import SimpleNamespace
    from backend import llm

    client, _, _ = learner()
    secret = "gsk_example_not_an_xai_credential"
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.setenv("XAI_API_KEY", secret)
    monkeypatch.setenv("GROK_MODEL", "old-xai-model")
    path = save_note(client, "Caching", "Short lifetimes limit how long cached data can remain stale. Clients must check expiry before using a cached value.")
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
                "takeaway": 0,
                "sections": [{"heading": "Conditions and trade-offs", "paragraphs": [],
                              "bullets": [1]}],
            })},
        }]})

    transport = httpx.MockTransport(provider)
    monkeypatch.setattr(llm, "httpx", SimpleNamespace(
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
    assert result["sections"][0]["heading"] == "Conditions and trade-offs"
    assert result["sections"][0]["bullets"] == ["Clients must check expiry before using a cached value."]
    assert client.post(endpoint).raise_for_status().json() == result
    assert calls == ["/openai/v1/models", "/openai/v1/chat/completions"]

    client.put("/me", json={**settings, "brief_provider": "xai"}).raise_for_status()
    assert client.get(path + "/digest").json()["revision"] is None
    assert client.post(endpoint).status_code == 403
    assert len(calls) == 2


def test_revision_preserves_qualifications_and_rejects_generated_claims():
    import pytest
    from pydantic import ValidationError
    text = "The cache stores " + "temporary session records, " * 20 + "only for test accounts."
    exception = "All users have access. However, this applies only to the sandbox."
    quotes = reading.highlights([{"passage": text + " " + exception, "ordinal": 4}], "Session records")
    assert {q["quote"] for q in quotes} == {text, exception}
    assert {q["ordinal"] for q in quotes} == {4}
    for invalid in (True, "0", {"text": "The cache stores every record.", "evidence": [0]}):
        with pytest.raises(ValidationError):
            reading.ReadingNotes.model_validate({"takeaway": invalid, "sections": []})
    with pytest.raises(ValidationError):
        reading.ReadingNotes.model_validate({"takeaway": 0, "sections": [
            {"heading": "Redis never loses data", "paragraphs": [0], "bullets": []}]})


def test_graph_does_not_turn_partial_durations_or_corrections_into_facts():
    from backend.design_comparisons import extract_facts
    for text in ("Redis stores data with a 1.5 minute TTL.", "Redis stores data with a 5-10 minute TTL.",
                 "Redis keys expire after 5 minutes and 30 seconds.",
                 "Redis keys expire after 5 minutes. However, that setting was rejected.",
                 "Redis keys expire after 5 minutes only in development.",
                 "Redis stores data with an approximately 5 minute TTL."):
        facts = list(extract_facts(text, 0, [(0, 5, "Redis")]))
        assert not any(f[1] == "TTL" for f in facts), text


def test_chunk_boundaries_never_turn_a_partial_claim_into_a_takeaway():
    from backend.evidence import complete_statements
    passages = [{"ordinal": 0, "passage": "Redis stores all sessions. "},
                {"ordinal": 1, "passage": "However, this was only a proposal."}]
    assert complete_statements(passages, "passage") == {0: [], 1: []}
    passages[0]["passage"] = "Caching is enabled "
    passages[1]["passage"] = "only for signed-in users."
    brief = reading.local_brief(reading.highlights(passages, "Cache"))
    assert brief["full_text"]
    assert "".join(q["quote"] for q in brief["evidence"]) == "Caching is enabled only for signed-in users."


def test_old_truncated_highlights_and_paraphrases_are_never_reused():
    source = "Only development builds use the local database."
    row = {"id": "test", "title": "Storage", "kind": "note", "passage": source,
           "highlights": [{"ordinal": 0, "quote": "Only development"}],
           "grok": {"format": "revision-brief/v2", "takeaway": "Every build uses the local database."},
           "ai_processing": True, "brief_provider": "groq", "grok_consent_version": 1, "ai_consent_version": 1,
           "review_count": 0, "due_at": None, "reviewed_at": None, "version": 1}
    excerpts = reading.source_highlights(None, None, row, [])
    result = reading.digest_response(row, excerpts)
    assert result["revision"] is None
    assert result["brief"]["takeaway"] == source
