"""Regression cases for misleading omissions and false connections in the learner's view."""

import pytest

from backend import knowledge_comparison as comparison, reading
from backend.design_comparisons import extract_facts
from backend.tests.test_knowledge_comparison import CHAT, FEED, QUEUE, candidate, enable_formatter, learner, save
from backend.tests.test_source_grounding import database


def test_brief_keeps_short_rules_and_overflow_even_if_formatter_selects_only_the_lead(monkeypatch):
    client, _, _ = learner()
    enable_formatter(client, monkeypatch)
    opening = "The session service stores state in a durable database."
    rules = [f"Region {i} must retain logs for {i} days." for i in range(1, 19)]
    rules.extend(["TTL is 5s.", "Do not retry."])
    text = " ".join([opening, *rules])
    path = "/sources/" + save(client, "Session service", text)
    digest = client.get(path + "/digest").raise_for_status().json()
    assert digest["additional"]
    local = digest["brief"]["evidence"]
    assert {e["quote"] for e in local + digest["additional"]} == {opening, *rules}
    assert all(e["quote"] in text for e in local)
    assert client.get(path).json()["digest"] == digest

    def provider(_prompt, _inputs, schema, *_args, **_kwargs):
        return "mock", schema.model_validate({"takeaway": 0, "sections": []})

    monkeypatch.setattr(reading, "structured_response", provider)
    formatted = client.post(path + "/digest/format").raise_for_status().json()
    assert formatted["evidence"] == local
    assert formatted["sections"] == digest["brief"]["sections"]


def test_late_warnings_and_dependent_sentences_survive_ranking():
    opening = "The gateway stores a copy of the response. It must discard the copy after 15 seconds."
    tail = ["TTL is 5s.", "Do not retry.", "Avoid loops.", "Writes may fail."]
    pages = [{"ordinal": 0, "passage": opening}]
    pages.extend({"ordinal": i, "passage": f"The gateway handles HTTP requests in region {i}."}
                 for i in range(1, 35))
    pages.append({"ordinal": 35, "passage": " ".join(tail)})
    brief = reading.local_brief(reading.highlights(pages, "Gateway response"))
    quotes = {entry["quote"] for entry in brief["evidence"]}
    assert {opening, *tail} <= quotes
    assert not any(q.startswith("It ") for q in quotes)


def test_uncertain_boundaries_are_flagged_without_promoting_partial_claims():
    first = "The account service uses Redis to store client profiles."
    pages = [{"ordinal": 0, "passage": first + " Redis stores all account balances."},
             {"ordinal": 1, "passage": "This was rejected. The ledger stores balances instead."}]
    material, context = reading.revision_material(pages)
    assert context == [0, 1]
    assert material[0] == [first]
    assert material[1] == ["The ledger stores balances instead."]


def test_cues_rotate_without_revealing_the_missing_fact_or_conflating_answers():
    quotes = [{"quote": q} for q in (
        "Workers retry only if the request is idempotent.", "Records expire after five days.",
        "Clients must reconnect.", "Clients must validate requests.")]
    cards = reading.recall_cards(quotes, 0)
    assert len(cards) == 2
    assert cards[0]["cue"] == "Workers retry"
    assert "five days" not in cards[1]["cue"]
    assert reading.recall_card(quotes, 1) == cards[1]
    assert reading.recall_card(quotes, 2) == cards[0]


@pytest.mark.parametrize("suffix", [
    "This was rejected.", "The proposal was rejected.", "In staging only.", "Never in production.",
    "That approach was abandoned.", "This option is no longer supported.", "It is only used for tests.",
])
def test_scoped_or_retracted_setting_is_not_a_standalone_fact(suffix):
    claim = "Redis keys expire after 60 seconds."
    text = claim + " " + suffix
    assert not list(extract_facts(text, 0, [(0, 5, "Redis")]))
    assert reading.highlights([{"ordinal": 0, "passage": text}], "Redis")[0]["quote"] == text
    proposed = comparison.Decisions.model_validate({"decisions": [candidate(claim)]})
    assert not list(comparison.certified_decisions(proposed, [{"ordinal": 0, "page": 1, "text": text}]))


def test_graph_distinguishes_normalized_agreement_from_differences_and_rejects_uploads():
    client, _, _ = learner()
    source = save(client, "User data", "Redis stores profiles in a hash. Each key expires after 1 minute.")
    peer = save(client, "Order data", "Redis stores orders in a list. Each key expires after 60 seconds.")
    save(client, "Old choice", "Redis stores orders in a string. This was rejected.")
    edge, = client.get(f"/sources/{source}/graph").raise_for_status().json()["connections"]
    assert edge["source"]["id"] == peer
    assert {p["facet"]: p["differs"] for p in edge["comparisons"][0]["points"]} == {
        "Storage structure": True, "TTL": False}
    upload = "Clients send messages to workers via WebSocket."
    download = "The service pushes messages to subscribers via SSE."
    push = save(client, "Updates", download)
    save(client, "Uploads", upload)
    assert client.get(f"/sources/{push}/graph").json()["connections"] == []
    assert comparison.incompatible_layers([{"mechanism": s} for s in (download, upload)],
                                          "How do users receive updates?")


def test_context_cannot_promote_a_proposal_to_a_reported_deployment():
    note = "This is a proposed architecture."
    quote = "Redis stores account profiles in a hash."
    result = comparison.Decisions.model_validate({"decisions": [
        candidate(quote, scope="reported", context=[{"ordinal": 0, "text": note}])]})
    assert not list(comparison.certified_decisions(result, [{"ordinal": 0, "page": 1, "text": note + " " + quote}]))


def test_graph_compares_the_documented_example_and_cites_the_receiver():
    client, _, _ = learner()
    chat = save(client, "Chat", CHAT)
    feed = save(client, "Feed", FEED)
    save(client, "Queue", QUEUE)
    edge, = client.get(f"/sources/{chat}/graph").raise_for_status().json()["connections"]
    assert edge["source"]["id"] == feed
    assert edge["topic"] == "Client updates"
    assert edge["evidence"]["related"]["quote"] == FEED


def test_bare_keys_are_bound_to_the_component_and_wrapped_conditions_prevent_extraction():
    text = "Redis stores profiles in a hash. Keys expire after 60 seconds."
    facts = list(extract_facts(text, 0, [(0, 5, "Redis")]))
    ttl, = [fact for fact in facts if fact[1] == "TTL"]
    assert ttl[0] == "Redis" and text[ttl[-2]:ttl[-1]] == text
    assert not list(extract_facts("Redis stores profiles in a hash\nif the user is active.", 0, [(0, 5, "Redis")]))


def test_shared_topic_keeps_the_qualifying_sentence():
    client, _, _ = learner()
    source = save(client, "Isolation", "Snapshot isolation is a technique for reading consistent versions.")
    qualified = "Snapshot isolation requires additional protection against write skew. However, this depends on the workload."
    save(client, "Database anomalies", qualified)
    assert not client.get(f"/sources/{source}/graph").json()["connections"]
    edge, = client.get(f"/sources/{source}/graph/topics").raise_for_status().json()["connections"]
    excerpt = edge["evidence"]["related"]
    assert excerpt["before"] + excerpt["match"] + excerpt["after"] == qualified == excerpt["quote"]
