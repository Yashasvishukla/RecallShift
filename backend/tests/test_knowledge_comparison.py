from uuid import uuid4

import pytest

from backend import import_worker, knowledge_comparison as comparison
from backend.tests.test_daily_practice import learner
from backend.tests.test_source_grounding import database


CHAT = (
    "In this reference design, chat clients send and receive messages over a persistent WebSocket. "
    "The same connection carries traffic in both directions because participants exchange messages."
)
FEED = (
    "This feed design pushes notifications over server-sent events. "
    "Subscribers only receive live updates, so a one-way stream is sufficient."
)
QUEUE = "A Kafka log buffers ingestion jobs and lets internal workers replay them after a failure."


def save(client, title, text):
    source_id = str(uuid4())
    client.post("/sources", json={"id": source_id, "title": title, "passage": text}).raise_for_status()
    return source_id


def enable_formatter(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    client.put("/me", json={"budget": 10, "timezone": "Asia/Kolkata",
                           "ai_processing": True, "brief_provider": "openrouter"}).raise_for_status()


def review(index, sources, **overrides):
    return {"id": index, "supported_sources": sources, "neutral_question": True,
            "same_function": True, "meaningful_difference": True, "unambiguous": True, **overrides}


def test_compares_functional_choices_from_full_readings_and_audits_alignment(monkeypatch):
    client, _, _ = learner()
    other, _, _ = learner()
    prefix = "General discussion about product requirements. " * 190
    chat = save(client, "Interactive chat tutorial", prefix + "\n\n" + CHAT)
    feed = save(client, "Subscription feed tutorial", FEED)
    queue = save(client, "Ingestion pipeline", QUEUE)
    hidden = save(other, "Private architecture", "Redis streams are used in an unrelated private architecture.")
    monkeypatch.setattr(comparison, "BATCH_CHARS", 2400)
    enable_formatter(client, monkeypatch)
    seen = set()

    def formatter(_instructions, inputs, schema, _name, *_args, **_kwargs):
        if schema == comparison.Decisions:
            decisions = []
            for passage in inputs["passages"]:
                seen.add((inputs["title"], passage["ordinal"]))
                for quote, role in (
                    (CHAT, "Exchange live messages"),
                    (FEED, "Push notifications"),
                    (QUEUE, "Buffer work"),
                ):
                    if quote in passage["text"]:
                        mechanism, separator, rationale = quote.partition(". ")
                        decisions.append({
                            "role": role, "mechanism": {"ordinal": passage["ordinal"], "text": mechanism + separator.strip()},
                            "rationale": {"ordinal": passage["ordinal"], "text": rationale} if rationale else None,
                            "tradeoff": None, "scope": "proposed", "context": [],
                        })
            # A syntactically valid response with invented evidence is excluded before alignment.
            decisions.append({
                "role": "Cache presence", "rationale": None, "tradeoff": None, "scope": "reported", "context": [],
                "mechanism": {"ordinal": inputs["passages"][0]["ordinal"], "text": "Redis is used in all three designs."},
            })
            return "test", schema.model_validate({"decisions": decisions})
        if schema == comparison.Comparison:
            by_source = {item["source"]: item["id"] for item in inputs["decisions"]}
            assert len(inputs["decisions"]) == 3
            assert 0 not in [q["ordinal"] for d in inputs["decisions"] if d["source"] == 0 for q in d["evidence"]]
            return "test", schema.model_validate({"rows": [
                {"question": "How do clients receive live updates?", "decision_ids": [by_source[0], by_source[1]]},
                {"question": "Does the update transport buffer background work?", "decision_ids": [by_source[0], by_source[2]]},
                {"question": "How are failed connections recovered?", "decision_ids": [by_source[0], by_source[1]]},
                {"question": "Can the same decision populate two columns?", "decision_ids": [by_source[1], by_source[1]]},
            ]})
        assert schema == comparison.EvidenceReview
        assert [row["id"] for row in inputs["rows"]] == [0, 1]
        assert CHAT in inputs["rows"][0]["cells"][0]["passages"][0]["text"]
        assert inputs["rows"][1]["question"] == "How are failed connections recovered?"
        return "test", schema.model_validate({"reviews": [
            review(0, [0, 1]), review(1, [0, 1], unambiguous=False),
        ]})

    monkeypatch.setattr(comparison, "structured_response", formatter)
    catalog = client.get("/reading/comparison/sources").raise_for_status().json()["sources"]
    assert {item["id"] for item in catalog} == {chat, feed, queue}
    assert all(item["studied_today"] for item in catalog)
    assert client.post("/reading/comparison", json={"source_ids": [chat, hidden]}).status_code == 404
    assert client.post("/reading/comparison", json={"source_ids": [chat, chat]}).status_code == 422

    result = client.post("/reading/comparison", json={"source_ids": [chat, feed, queue]}).raise_for_status().json()
    assert [item["id"] for item in result["sources"]] == [chat, feed, queue]
    row, = result["rows"]
    assert row["question"] == "How do clients receive live updates?"
    assert [cell["mechanism"] for cell in row["cells"]] == [text.split(". ")[0] + "." for text in (CHAT, FEED)]
    assert [cell["rationale"] for cell in row["cells"]] == [text.split(". ")[1] for text in (CHAT, FEED)]
    assert all(cell["mechanism"] == cell["evidence"][0]["quote"] for cell in row["cells"])
    assert [cell["scope"] for cell in row["cells"]] == ["proposed", "proposed"]
    assert all("role" not in cell for cell in row["cells"])
    chat_chunks = client.get("/sources/" + chat).raise_for_status().json()["chunks"]
    assert len(chat_chunks) > 3
    assert all(("Interactive chat tutorial", chunk["ordinal"]) in seen for chunk in chat_chunks)


def test_mention_only_readings_abstain_and_require_consent(monkeypatch):
    client, _, _ = learner()
    first = save(client, "First reading", "Kafka and Redis are mentioned in the article's glossary.")
    second = save(client, "Second reading", "Redis and Kafka appear in the list of related technologies.")
    picked = {"source_ids": [first, second]}

    def formatter(_instructions, _inputs, schema, _name, *_args, **_kwargs):
        assert schema == comparison.Decisions
        return "test", schema.model_validate({"decisions": []})

    monkeypatch.setattr(comparison, "structured_response", formatter)
    assert client.post("/reading/comparison", json=picked).status_code == 403
    enable_formatter(client, monkeypatch)
    assert client.post("/reading/comparison", json=picked).raise_for_status().json()["rows"] == []


def candidate(mechanism, **fields):
    return {"role": "Store sessions", "scope": "proposed", "context": [],
            "mechanism": {"text": mechanism, "ordinal": 0}, "rationale": None, "tradeoff": None, **fields}


CLAIM = "Redis stores all sessions."


@pytest.mark.parametrize("source,quote", [
    ("It is incorrect to say that " + CLAIM, CLAIM),
    (CLAIM[:-1] + " only in test environments.", CLAIM[:-1]),
    (CLAIM + " However, that proposal was rejected.", CLAIM),
    (CLAIM + " " + CLAIM, CLAIM),
    ("We previously used Redis to store sessions.", "We previously used Redis to store sessions."),
    ("We could use Redis to store sessions.", "We could use Redis to store sessions."),
    ("Redis is mentioned in the glossary.", "Redis is mentioned in the glossary."),
])
def test_rejects_ambiguous_clipped_and_unasserted_mechanisms(source, quote):
    result = comparison.Decisions.model_validate({"decisions": [candidate(quote)]})
    assert not list(comparison.certified_decisions(result, [{"ordinal": 0, "page": 1, "text": source}]))


def test_invalid_optional_evidence_rejects_whole_decision():
    reason = "The payment worker needs durable receipts."
    passages = [{"ordinal": i, "page": i+1, "text": text} for i, text in enumerate([CLAIM, FEED, reason])]
    result = comparison.Decisions.model_validate({"decisions": [
        candidate(CLAIM, rationale={"ordinal": 2, "text": reason}),
        candidate(CLAIM, tradeoff={"ordinal": 1, "text": reason}),
        candidate(CLAIM, context=[{"ordinal": 1, "text": FEED[:25]}]),
        candidate(CLAIM),
    ]})
    cell, = comparison.certified_decisions(result, passages)
    assert cell["mechanism"] == CLAIM and cell["rationale"] is None and cell["tradeoff"] is None


def test_reviewer_must_check_every_source_and_every_criterion(monkeypatch):
    rows = [{"question": "How are sessions stored?", "cells": [
        {"source": i, "evidence": [{"ordinal": 1, "quote": text}]} for i, text in enumerate((CHAT, FEED))
    ]}]
    sources = [{"id": i, "title": "Reading"} for i in range(2)]
    passages = {i: [{"ordinal": 0, "text": "An earlier proposal."}, {"ordinal": 1, "text": text},
                    {"ordinal": 2, "text": "The design was abandoned."}] for i, text in enumerate((CHAT, FEED))}
    def provider(_prompt, data, schema, *_args, **_kwargs):
        assert data["rows"][0]["cells"][0]["nearby"][1]["text"] == "The design was abandoned."
        return "mock", schema.model_validate({"reviews": reviews})
    monkeypatch.setattr(comparison, "structured_response", provider)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    yes = review(0, [0, 1])
    for reviews in ([], [yes, yes], [review(-1, [0, 1])], [review(0, [0])], [review(0, [0, 0])],
                    [review(0, [0, 1], neutral_question=False)], [review(0, [0, 1], unambiguous=False)],
                    [review(0, [0, 1], meaningful_difference=False)], [review(0, [0, 1], same_function=False)]):
        assert not comparison.review_comparison(comparison.formatter_settings(), rows, sources, passages, [])


def test_alignment_excludes_cosmetic_differences_conflicts_and_leading_questions(monkeypatch):
    def provider(_prompt, data, schema, *_args, **_kwargs):
        return "mock", schema.model_validate({"rows": [
            {"question": "How long are sessions retained?", "decision_ids": [0, 1]},
            {"question": "Why is this always faster?", "decision_ids": [0, 2]},
            {"question": "How do the designs differ?", "decision_ids": [-1, 2]},
        ]})
    monkeypatch.setattr(comparison, "structured_response", provider)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test")
    sources = [{"title": "Reading"}] * 3
    decisions = [{"source": i, "role": "Store sessions", "mechanism": text, "scope": "proposed"}
                 for i, text in enumerate(("Postgres sessions expire after 1 minute.",
                                         "PostgreSQL sessions expire after 60 seconds.", CLAIM))]
    assert not comparison.compare_decisions(comparison.formatter_settings(), sources, decisions)
    decisions[1]["mechanism"] = "Postgres sessions expire after 5 minutes."
    assert len(comparison.compare_decisions(comparison.formatter_settings(), sources, decisions)) == 1
    decisions[2]["source"] = 0
    assert not comparison.compare_decisions(comparison.formatter_settings(), sources, decisions)


def test_conflicting_source_values_block_a_cherry_picked_quote(monkeypatch):
    client, _, _ = learner()
    first = "Redis keys expire after 1 minute."
    second = "Redis keys expire after 10 minutes."
    ids = [save(client, "Session variants", first + " Redis keys expire after 5 minutes."),
           save(client, "Sessions", second)]
    enable_formatter(client, monkeypatch)

    def provider(_prompt, inputs, schema, *_args, **_kwargs):
        assert schema is comparison.Decisions
        # A mistaken extractor sees just one of the conflicting TTLs.
        chosen = first if first in inputs["passages"][0]["text"] else second
        return "mock", schema.model_validate({"decisions": [candidate(chosen)]})

    monkeypatch.setattr(comparison, "structured_response", provider)
    result = client.post("/reading/comparison", json={"source_ids": ids}).raise_for_status().json()
    assert result["rows"] == []


def test_proposal_cannot_be_labeled_as_reported_implementation():
    text = CHAT.split(". ")[0] + "."
    result = comparison.Decisions.model_validate({"decisions": [candidate(text, scope="reported")]})
    assert not list(comparison.certified_decisions(result, [{"ordinal": 0, "page": 1, "text": CHAT}]))


def test_comparison_stops_if_permission_changes_before_alignment(monkeypatch):
    client, _, _ = learner()
    ids = [save(client, "Sessions", CLAIM), save(client, "Queue", QUEUE)]
    enable_formatter(client, monkeypatch)

    def provider(_prompt, inputs, schema, *_args, **_kwargs):
        assert schema is comparison.Decisions
        if inputs["title"] == "Sessions":
            client.put("/me", json={"budget": 10, "timezone": "UTC", "ai_processing": False}).raise_for_status()
        return "mock", schema.model_validate({"decisions": [candidate(inputs["passages"][0]["text"])]})

    monkeypatch.setattr(comparison, "structured_response", provider)
    assert client.post("/reading/comparison", json={"source_ids": ids}).status_code == 409


def test_pending_conflict_index_stops_comparison_before_provider_call(monkeypatch):
    client, _, _ = learner()
    ids = [save(client, "Sessions", CLAIM), save(client, "Queue", QUEUE)]
    enable_formatter(client, monkeypatch)
    owner = client.get("/me").json()["id"]
    with import_worker.worker_connection() as db:
        with db.transaction():
            import_worker.scope(db, owner)
            db.execute("UPDATE import_jobs SET design_backfill=true WHERE owner=%s AND source_id=%s", (owner, ids[0]))
        monkeypatch.setattr(comparison, "structured_response", lambda *_a, **_kw: pytest.fail("sent early"))
        response = client.post("/reading/comparison", json={"source_ids": ids})
        assert response.status_code == 409 and "conflicting choices" in response.json()["detail"]
        assert import_worker.process_one(db)
