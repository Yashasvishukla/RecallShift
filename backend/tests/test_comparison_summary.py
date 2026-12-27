"""Ground-truth fixtures for local comparison coverage, scope and provenance."""
from uuid import uuid4

import pytest

from backend import import_worker, knowledge_comparison
from backend.design_comparisons import extract_facts
from backend.tests.test_hourly_insights import account, inbox, make_due, run
from backend.tests.test_knowledge_comparison import save
from backend.tests.test_source_grounding import database, process

SUMMARY = "/reading/comparison/summary"
STANDARD = ("Kafka buffers order events. We use one Kafka topic per tenant. "
            "Each Kafka topic has 12 partitions. Kafka partitions events by tenant_id. "
            "Kafka workers process records in batches. Kafka consumers share one consumer group.")
EXCEPTION = ("Kafka buffers order events. We use one shared Kafka topic. "
             "Each Kafka topic has 48 partitions. Kafka partitions events by order_id. "
             "Kafka workers process records one at a time. Kafka consumers use separate consumer groups.")


def summary(client, ids):
    return client.post(SUMMARY, json={"source_ids": ids}).raise_for_status().json()


def counts(point):
    return {choice["value"]: len(choice["evidence"]) for choice in point["choices"]}


def test_fifteen_readings_one_outlier_across_ingestion_inbox_graph_and_picker(monkeypatch):
    client, owner = account()
    monkeypatch.setattr(knowledge_comparison, "structured_response", lambda *_a, **_kw: pytest.fail("external call"))
    # Shared lead words, repeated assertions, and additional settings in a late chunk.
    prefix = "Kafka buffers order events. " + "Other observations on capacity. " * 80 + "\n\n"
    ids = [save(client, f"Tenant {i}", STANDARD + " Each Kafka topic has 12 partitions.") for i in range(14)]
    outlier = client.post("/sources", json={"kind": "text", "id": str(uuid4()), "title": "Archive",
                          "passage": prefix + EXCEPTION}).raise_for_status().json()["id"]
    ids.append(outlier)
    process(2)
    assert client.get("/reading/comparison/sources").json()["max_local_sources"] == 15
    result = summary(client, ids)
    assert [s["id"] for s in result["sources"]] == ids
    points = {p["facet"]: p for p in result["points"]}
    assert {k: counts(v) for k, v in points.items()} == {
        "Topic layout": {"one topic per tenant": 14, "one shared topic": 1},
        "Partitions per topic": {"12": 14, "48": 1},
        "Partition key": {"tenant_id": 14, "order_id": 1},
        "Worker batching": {"in batches": 14, "one at a time": 1},
        "Consumer groups": {"one shared group": 14, "separate groups": 1},
        "Role": {"buffer": 15},
    }
    assert result["points"][-1]["facet"] == "Role"
    for point in result["points"][:-1]:
        majority, minority = point["choices"]
        assert {r["source_id"] for r in majority["evidence"]} == set(ids[:14])
        citation, = minority["evidence"]
        assert citation["ordinal"] > 0 and citation["source_id"] == outlier
        assert citation["quote"] in EXCEPTION
    make_due(owner)
    assert run(owner) == 15
    item, = inbox(client)
    assert len(item["sources"]) == 15 and item["points"] == result["points"]
    assert len(item["contexts"]) == 2
    edge, = client.get(f"/sources/{outlier}/graph").json()["connections"][:1]
    partitions = next(p for p in edge["comparisons"][0]["points"] if p["facet"] == "Partitions per topic")
    assert partitions["evidence"]["focus"]["choice"] == "48"
    assert partitions["evidence"]["related"]["choice"] == "12"


def test_unknown_is_not_disagreement_and_conflict_is_local_to_one_dimension():
    client, owner = account()
    ids = [save(client, "First", STANDARD), save(client, "Second", STANDARD),
           save(client, "Variants", STANDARD + " Each topic has 24 partitions."),
           save(client, "Unspecified", "Kafka buffers orders. Each Kafka topic has about 12 partitions.")]
    result = summary(client, ids)
    partitions = next(p for p in result["points"] if p["facet"] == "Partitions per topic")
    assert partitions["conflicts"] == [ids[2]] and counts(partitions) == {"12": 2}
    assert counts(next(p for p in result["points"] if p["facet"] == "Topic layout")) == {"one topic per tenant": 3}
    assert len(result["sources"]) == 4
    make_due(owner)
    run(owner)
    item, = inbox(client)
    assert item["points"] == result["points"] and len(item["sources"]) == 4


def test_counts_for_equivalent_units_and_same_intro_different_settings():
    client, owner = account()
    ids = [save(client, "Cart", "Redis stores sessions in a hash. Each key expires after 60 seconds."),
           save(client, "Session", "Redis stores sessions in a hash. Each key expires after 1 minute."),
           save(client, "Guest", "Redis stores sessions in a hash.")]
    points = summary(client, ids)["points"]
    assert {p["facet"]: counts(p) for p in points} == {"Storage structure": {"hash": 3}, "TTL": {"1 minute": 2}}
    make_due(owner)
    run(owner)
    item, = inbox(client)
    assert item["points"] == points and len(item["contexts"]) == 2
    client.post("/reading/insights/" + item["id"] + "/read").raise_for_status()
    save(client, "Copy", "Redis stores sessions in a hash.")
    make_due(owner)
    run(owner)
    updated, = inbox(client)
    assert updated["id"] == item["id"] and updated["read_at"]
    assert counts(updated["points"][0]) == {"hash": 4}


def test_conflict_only_reading_counts_in_denominator_without_an_alert_or_claim():
    client, owner = account()
    first = save(client, "Main", "Each Kafka topic has 8 partitions.")
    second = save(client, "Partner", "Each Kafka topic has 4 partitions.")
    make_due(owner)
    run(owner)
    original, = inbox(client)
    conflict = save(client, "Unclear", "Each Kafka topic has 4 partitions. Each topic has 8 partitions.")
    make_due(owner)
    run(owner)
    item, = inbox(client)
    assert item["id"] == original["id"] and len(item["sources"]) == 3
    assert {row["source_id"] for row in item["contexts"]} == {first, second}
    point, = item["points"]
    assert point["conflicts"] == [conflict] and counts(point) == {"8": 1, "4": 1}


def test_local_comparison_rechecks_owner_cardinality_and_index_readiness():
    client, owner = account()
    other, _ = account()
    a = save(client, "A", STANDARD)
    b = save(client, "B", EXCEPTION)
    private = save(other, "Private", EXCEPTION)
    for ids, code in (([a], 422), ([a, a], 422), ([a, private], 404), ([a, b] * 8, 422)):
        assert client.post(SUMMARY, json={"source_ids": ids}).status_code == code
    with import_worker.worker_connection() as db:
        db.execute("UPDATE import_jobs SET design_backfill=true WHERE owner=%s AND source_id=%s", (owner, b))
        try:
            assert client.post(SUMMARY, json={"source_ids": [a, b]}).status_code == 409
        finally:
            db.execute("UPDATE import_jobs SET design_backfill=false WHERE owner=%s AND source_id=%s", (owner, b))


@pytest.mark.parametrize("line", [
    "A Kafka cluster has 12 partitions.", "Our Kafka topic has 12 partitions in staging.",
    "Each Kafka topic has 12 to 24 partitions.", "Each Kafka topic has 12 partitions. This was rejected.",
    "Kafka workers might process messages in batches.", "We used to create one Kafka topic per tenant.",
    "Kafka has 12 workers.", "Kafka uses 3 replicas per topic.", "Kafka uses up to 12 partitions per topic.",
    "Kafka partitions events by tenant_id or user_id.", "We create one Kafka topic per tenant only for tests.",
    "Each Kafka topic has 12 partitions\nwhen traffic rises.", "Redis workers process Kafka events in batches.",
    "We use Kafka because another team buffers orders.", "Kafka workers process records in batches?",
    "For example:\nEach Kafka topic has 48 partitions.", "We no longer use Kafka. Kafka uses one topic per tenant.",
    "Each topic has 12 partitions.", "We use Kafka.\n\nEach topic has 12 partitions.",
])
def test_no_inferred_or_partial_settings(line):
    assert not list(extract_facts(line, 0, [(0, len(line), "Kafka")]))


@pytest.mark.parametrize(("line", "facet", "value"), [
    ("We use Kafka with one topic per event type.", "Topic layout", "one topic per event type"),
    ("Kafka topics are created automatically.", "Topic creation", "automatically"),
    ("We create Kafka topics at startup.", "Topic creation time", "at startup"),
    ("Apache Kafka uses 10 partitions per topic.", "Partitions per topic", "10"),
    ("We use 8 partitions per Kafka topic.", "Partitions per topic", "8"),
    ("Kafka topics are partitioned by account ID.", "Partition key", "account_id"),
    ("Kafka workers process events in parallel.", "Worker concurrency", "in parallel"),
    ("Kafka consumers read messages in batches.", "Consumer reads", "in batches"),
])
def test_explicit_kafka_facts_are_cited_verbatim(line, facet, value):
    assert list(extract_facts(line, 54, [])) == [("Kafka", facet, value, line, 54, 54 + len(line))]


def test_combined_topic_configuration_and_unsupported_suffix():
    line = "We use one Kafka topic per tenant with 12 partitions each."
    assert list(extract_facts(line, 0, [])) == [
        ("Kafka", "Topic layout", "one topic per tenant", line, 0, len(line)),
        ("Kafka", "Partitions per topic", "12", line, 0, len(line)),
    ]
    assert not list(extract_facts(line[:-1] + " only in tests.", 0, []))
    assert not list(extract_facts("Kafka workers process events in batches with 12 partitions.", 0, []))
