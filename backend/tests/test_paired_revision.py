"""End-to-end checks for the default pair and revision coverage."""
import base64
from uuid import uuid4

import pymupdf
import pytest

from backend import import_worker, knowledge_comparison, reading
from backend.design_comparisons import extract_facts
from backend.tests.test_hourly_insights import FEED, ORDER, account, inbox, make_due, run
from backend.tests.test_knowledge_comparison import CHAT, FEED as TRANSPORT, enable_formatter, save
from backend.tests.test_source_grounding import database, process

PAIR = "/reading/comparison/pair"


def pair(client, focus=None):
    params = {"source": focus} if focus else {}
    return client.get(PAIR, params=params).raise_for_status().json()["pair"]


def test_automatic_pair_prefers_context_over_mentions_recency_and_shorter_duplicates(monkeypatch):
    client, owner = account()
    other, _ = account()
    monkeypatch.setattr(knowledge_comparison, "structured_response", lambda *_a, **_k: pytest.fail("external request"))
    a = save(client, "Checkout", "Kafka buffers events. " + "Introductory material. " * 120 + "\n\n" + ORDER)
    b = save(client, "Feed", FEED)
    save(client, "Replay", "Kafka replays events.")
    for i in range(12):
        save(client, f"Duplicate {i}", "Kafka buffers events.")
    unrelated = save(client, "Overview", "We mention Kafka and its ecosystem.")
    private = save(other, "Private", "During sales, inventory uses Kafka to publish events because queues fill.")
    result = pair(client, a)
    assert result == pair(client, a) == pair(client)
    assert (result["topic"], result["facet"]) == ("Kafka", "Role")
    first, second = result["sides"]
    assert [s["source"]["id"] for s in result["sides"]] == [a, b]
    assert first["value"] == "buffer" and first["situation"] == "During peak traffic,"
    assert first["label"] == "Stated reason" and first["ordinal"] > 0
    assert second["value"] == "fan-out" and second["label"] == "Purpose"
    assert [first["quote"], second["quote"]] == [ORDER, FEED]
    for side in result["sides"]:
        original = client.get("/sources/" + side["source_id"]).json()["chunks"][side["ordinal"]]
        assert side["quote"] in original["passage"]
        assert " ".join(filter(None, [side["situation"], side["statement"], side["explanation"]])) == side["quote"]
    assert pair(client, unrelated) is None
    assert client.get(PAIR, params={"source": private}).status_code == 404
    assert pair(other) is None
    edge = client.get(f"/sources/{a}/graph").json()["connections"][0]
    assert edge["source"]["id"] == b and edge["evidence"]["focus"]["quote"] == ORDER
    make_due(owner)
    run(owner)
    item, = inbox(client)
    assert {s["quote"] for s in item["pair"]["sides"]} == {ORDER, FEED}


@pytest.mark.parametrize("text", [
    "Checkout uses Redis to store replay tokens.", "The team uses Redis to record which client publishes events.",
    "Redis stores the rate limiting configuration.", "Redis stores replay tokens for a broadcast.",
    "We will use Redis to cache profiles.", "Checkout might use Redis for buffering.",
    "The previous architecture used a cache. Redis caches profiles.",
    "Staging only:\n\nRedis caches profiles.", "We rejected this design.\n\nRedis buffers events.",
    "Redis caches profiles. This is no longer true.", "The team uses Redis to cache orders or queue payments.",
    "Redis caches orders and buffers messages.", "If the backup fails, Redis buffers records.",
    "The catalog uses Redis to cache results\nonly in tests.", "Redis cache entries contain timestamps.",
    "Redis stores a copy of the leaderboard documentation.", "Redis caches orders.\n- Only for testing.",
    "We use Redis to cache carts for testing.", "The old system uses Redis as a cache.",
    "Redis caches orders. We decided against this.", "Redis caches receipts for development only.",
    "We could use Kafka for buffering and Redis caches profiles.",
])
def test_no_implicit_role_or_setting_from_an_unrelated_keyword(text):
    assert list(extract_facts(text, 0, [(0, len(text), "Redis")])) == []


@pytest.mark.parametrize(("quote", "expected"), [
    ("In Chat, Redis tracks user presence.", "presence tracking"),
    ("When traffic surges, Redis buffers orders.", "buffer"),
    ("Checkout uses Redis as a distributed lock.", "locking"),
    ("Checkout uses Redis as a locking mechanism.", "locking"),
    ("Checkout caches product details in Redis.", "cache"),
    ("Redis is used by Billing to deduplicate events.", "deduplication"),
    ("Our API uses Redis for rate limiting.", "rate limiting"),
    ("Booking uses Redis to store user sessions.", "session storage"),
    ("Orders uses Redis as a message queue.", "queue"),
    ("Catalog uses Redis to cache replay tokens.", "cache"),
])
def test_explicit_roles_keep_the_entire_claim(quote, expected):
    roles = [f for f in extract_facts(quote, 50, [(50, 50 + len(quote), "Redis")]) if f[1] == "Role"]
    assert roles == [("Redis", "Role", expected, quote, 50, 50 + len(quote))]


def test_distinct_choices_required_and_full_source_denial_wins():
    client, _ = account()
    a = save(client, "Catalog", "Redis caches products.")
    save(client, "Also caching", "The account service uses Redis as a cache.")
    save(client, "Two roles", "Redis buffers events. Redis publishes updates.")
    save(client, "Removed", "Redis buffers orders. " + "Regional architecture. " * 160 + "\n\nWe no longer use Redis.")
    save(client, "Denied", "Redis buffers orders.\n\nRedis has been removed.")
    save(client, "No settings", "The stack includes Redis and Kafka.")
    save(client, "Chat", CHAT)
    save(client, "Feed", TRANSPORT)
    assert pair(client, a) is None and pair(client) is None
    assert not client.get(f"/sources/{a}/graph").json()["connections"]
    b = save(client, "Lock service", "Checkout uses Redis as a distributed lock.")
    result = pair(client, a)
    assert [s["source_id"] for s in result["sides"]] == [a, b]
    assert all(s["label"] is None and not s["explanation"] for s in result["sides"])


def test_reindex_excludes_both_focal_and_peer_without_falling_back_to_a_different_topic():
    client, owner = account()
    a = save(client, "One", "Redis keys expire after 60 seconds.")
    save(client, "Equivalent", "Redis keys expire after 1 minute.")
    assert pair(client) is None
    b = save(client, "Two", "Redis keys expire after 5 minutes.")
    assert [s["value"] for s in pair(client, a)["sides"]] == ["1 minute", "5 minutes"]
    with import_worker.worker_connection() as db:
        db.execute("UPDATE import_jobs SET design_backfill=true WHERE owner=%s AND source_id=%s", (owner, b))
        try:
            for focus in (a, b):
                assert client.get(PAIR, params={"source": focus}).json() == {"pair": None, "indexing": True}
        finally:
            db.execute("UPDATE import_jobs SET design_backfill=false WHERE owner=%s AND source_id=%s", (owner, b))


def test_pdf_and_paste_pair_before_embeddings_and_hourly_processing():
    client, _ = account()
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((50, 50), "Introduction to event delivery.")
        pdf.new_page().insert_text((50, 50), "The feed uses Kafka for fan-out.")
        data = base64.b64encode(pdf.tobytes()).decode()
    paths = []
    for body in ({"kind": "pdf", "filename": "Feed.pdf", "content": data}, {"kind": "text", "passage": ORDER}):
        result = client.post("/sources", json={"id": str(uuid4()), "title": body["kind"], **body})
        paths.append(result.raise_for_status().json()["id"])
    process(2)
    try:
        left, right = pair(client, paths[1])["sides"]
        assert [left["source_id"], right["source_id"]] == paths[::-1]
        assert right["page"] == 2 and right["ordinal"] == 1
        assert right["quote"] == "The feed uses Kafka for fan-out."
    finally:
        process(2)


def test_complete_revision_includes_ordinary_details_lists_and_exceptions_after_formatting(monkeypatch):
    client, _ = account()
    enable_formatter(client, monkeypatch)
    lines = [f"Shard {n} handles messages from region {n}." for n in range(60)]
    lines += ["The archive stores two copies. It keeps one offline.", "Clients must retry with the same ID.",
              "Workers use a shared queue", "Never drop receipts"]
    text = "\n".join("- " + line for line in [*lines, lines[0]])
    path = "/sources/" + save(client, "Routing", text) + "/digest"
    data = client.get(path).raise_for_status().json()
    extras = data["details"] + data["additional"]
    all_quotes = [item["quote"] for item in data["brief"]["evidence"] + extras]
    assert len(all_quotes) == len(lines) and set(all_quotes) == set(lines)
    assert len(data["details"]) > 8
    assert all(q["answer"] in text for q in data["questions"])
    assert all(item["quote"] in text for item in extras)

    def provider(prompt, inputs, schema, *_a, **_kw):
        return "mock", schema.model_validate({"takeaway": 0, "sections": []})

    monkeypatch.setattr(reading, "structured_response", provider)
    client.post(path + "/format").raise_for_status()
    after = client.get(path).json()
    assert after["revision"]["evidence"] == data["brief"]["evidence"]
    assert after["details"] == data["details"] and after["additional"] == data["additional"]


def test_unpunctuated_bullets_survive_chunk_boundaries_and_scope_stays_attached():
    client, _ = account()
    lines = [f"Encrypt partition {i}" for i in range(200)]
    text = "\n".join(f"{i + 1}. {line}" for i, line in enumerate(lines))
    data = client.get("/sources/" + save(client, "Checklist", text) + "/digest").json()
    assert data["passage_count"] > 1
    assert not data["context_passages"]
    quotes = [e["quote"] for e in data["brief"]["evidence"] + data["details"] + data["additional"]]
    assert sorted(quotes) == sorted(lines)
    vetoed = "Proposed architecture:\n\nRedis caches payment records."
    assert reading.revision_material([{"ordinal": 0, "passage": vetoed}]) == ({0: [vetoed]}, [])
    assert not list(extract_facts(vetoed, 0, [(0, len(vetoed), "Redis")]))


def test_soft_wrap_and_dependent_outcome_are_exact_and_cannot_supply_role():
    client, _ = account()
    quote = "At checkout, the store uses Redis to cache\nproduct prices. This reduces lookup latency."
    a = save(client, "Pricing", "Shipping. " + quote)
    b = save(client, "Reservations", "The booking service uses Redis for distributed locking. A payment worker publishes receipts.")
    first, second = pair(client, a)["sides"]
    assert first["quote"] == quote and first["value"] == "cache"
    assert first["label"] == "Result" and first["explanation"] == "This reduces lookup latency."
    assert second["source_id"] == b and second["value"] == "locking"
    assert second["label"] == "Purpose" and second["explanation"] == "for distributed locking."
    assert "worker" not in second["quote"]
    qualified = "Redis caches product prices\nonly for experiments."
    assert not list(extract_facts(qualified, 0, [(0, 5, "Redis")]))


def test_demo_alignment_never_borrows_an_extra_setting_from_a_third_source():
    from pathlib import Path
    folder = Path(__file__).parents[2] / "docs" / "examples"
    client, _ = account()
    a = save(client, "Checkout", "📌 Operational notes. " + (folder / "checkout.txt").read_text())
    b = save(client, "Feed", (folder / "feed.txt").read_text())
    save(client, "Other", "Kafka replays events. Kafka partitions events by user_id.")
    result = pair(client, a)
    assert result["facet"] == "Role"
    assert all("This keeps" in s["quote"] for s in result["details"][1]["sides"])
    assert [s["source_id"] for s in result["sides"]] == [a, b]
    assert [(d["facet"], [s["value"] for s in d["sides"]]) for d in result["details"]] == [
        ("Topic layout", ["one topic per tenant", "one shared topic"]),
        ("Partition key", ["order_id", "author_id"]),
    ]
    for item in [result, *result["details"]]:
        assert [s["source_id"] for s in item["sides"]] == [a, b]
        for side in item["sides"]:
            original = client.get("/sources/" + side["source_id"]).json()["chunks"][side["ordinal"]]
            assert original["passage"][side["start_pos"]:side["end_pos"]] == side["quote"]


def test_graph_reference_opens_a_supported_pair_and_keeps_case_context():
    client, _ = account()
    other, _ = account()
    assert client.get("/graph/reference").json() is None
    assert client.get("/graph/reference/topics").json() == []
    constraint = "This approach requires additional worker capacity."
    a = save(client, "Checkout", ORDER + " " + constraint + " We use one Kafka topic per tenant.")
    b = save(client, "Feed", FEED + " We use one shared Kafka topic.\n\nThe trade-off is a higher operating cost.")
    latest = save(client, "Unrelated", "An unrelated reading about orbital mechanics.")
    save(other, "Another design", "Kafka replays archived events.")
    assert client.get("/graph/reference/topics").json() == ["Kafka"]
    assert other.get("/graph/reference/topics").json() == []
    assert client.get("/graph/reference", params={"topic": "Redis"}).json() is None
    assert client.get(f"/sources/{latest}/graph").json()["connections"] == []
    default = client.get("/graph/reference").raise_for_status().json()
    assert {default["source"]["id"], default["connections"][0]["source"]["id"]} == {a, b}
    edge, = client.get(f"/sources/{a}/graph").raise_for_status().json()["connections"]
    assert edge["source"]["id"] == b
    point, layout = edge["comparisons"][0]["points"]
    assert point["facet"] == "Role" and layout["facet"] == "Topic layout"
    left, right = point["evidence"]["focus"], point["evidence"]["related"]
    limit = left["limit"]
    assert limit["quote"] == constraint
    assert left["context"][limit["quote_start"]:limit["quote_end"]] == constraint
    assert left["situation"] == "During peak traffic,"
    assert left["explanation"] == "because inventory workers drain them slowly."
    assert right["explanation"] == "so that subscribers can consume events independently."
    assert right["limit"] is None and layout["evidence"]["related"]["limit"] is None
    assert other.get("/graph/reference").json()["connections"] == []


def test_graph_reference_can_surface_transport_alignment():
    client, _ = account()
    ids = {save(client, "Chat client", CHAT), save(client, "Live feed", TRANSPORT)}
    data = client.get("/graph/reference").raise_for_status().json()
    edge, = data["connections"]
    assert {edge["source"]["id"], data["source"]["id"]} == ids
    assert client.get("/graph/reference/topics").json() == ["Client updates"]
    assert client.get("/graph/reference", params={"topic": "Client updates"}).json() == data
    point, = edge["comparisons"][0]["points"]
    assert point["facet"] == "Delivery method" and point["differs"]
    evidence = next(side for side in point["evidence"].values() if side["choice"] == "SSE")
    assert evidence["quote"] == TRANSPORT
    assert evidence["explanation"] == "so a one-way stream is sufficient."
