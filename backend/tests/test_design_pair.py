from uuid import uuid4

import pytest
from fastapi import HTTPException

from backend.design_pair import build_profiles, design_pair
from backend.knowledge_comparison import compare_designs
from backend.tests.pair_audit import challenge, measure


def test_role_audit():
    results = measure(True)
    assert all(not b or a==b for a,b in measure(True, challenge))
    assert sum(a == b for a, b in results) >= 43
    assert all(not output or output == reference for reference, output in results)


class Fixture:
    def __init__(self, rows, material, owner, sources):
        self.rows, self.material, self.owner, self.sources = rows, material, owner, sources

    def execute(self, sql, params):
        assert params[0] == self.owner
        if "studied_today" in sql:
            return [s for s in self.sources if s["id"] in params[1]]
        if "design_backfill" in sql:
            return self
        if "WITH ranked" in sql:
            return self.rows
        assert "FROM source_chunks" in sql
        return self

    def fetchall(self):
        return self.material

    def fetchone(self):
        return None


def test_pair_order_conflicts_and_grounding():
    a, b, owner = uuid4(), uuid4(), uuid4()
    sources = [dict(id=s, kind="text", title=name) for s, name in [(a, "Feed"), (b, "Orders")]]
    rows, material = [], []
    for sid, name, role, quote in [
        (a, "Kafka", "fan-out", "For live updates, the feed uses Kafka for fan-out so that workers can subscribe."),
        (b, "Kafka", "buffer", "During peak traffic, checkout uses Kafka to buffer orders because workers drain them slowly."),
        (a, "Redis", "cache", "Redis caches user profiles."),
        (b, "Redis", "queue", "Another system uses Redis as a queue."),
    ]:
        ordinal = int(name == "Redis")
        passage = "🗂. " + quote + " This approach requires spare capacity."
        material.append(dict(source_id=sid, ordinal=ordinal, page=1, passage=passage))
        rows.append(dict(source_id=sid, topic=name, facet="Role", choice=role, quote=quote,
                         ordinal=ordinal, page=1, start_pos=3, end_pos=3+len(quote), conflicting=False))
    rows.append(dict(rows[0], facet="Partition key", conflicting=True))
    db = Fixture(rows, material, owner, sources)
    data = compare_designs(b, a, owner, db)
    assert [s["id"] for s in data["sources"]] == [b, a]
    assert data["sources"][0]["profile"]["Workload"]["quote"] == rows[1]["quote"]
    points = {(p["topic"], p["facet"]): p for p in data["points"]}
    assert points["Kafka", "Partition key"]["conflicts"] == [a]
    assert points["Redis", "Role"]["coverage"] == 1
    assert points["Kafka", "Role"]["coverage"] == 2
    for group in points["Kafka", "Role"]["choices"]:
        item, = group["evidence"]
        quote = next(p["passage"] for p in material if p["ordinal"] == 0 and p["source_id"] == item["source_id"])
        assert item["explanation"] and item["quote"] == quote[item["start_pos"]:item["end_pos"]]
        assert item["limit"]["quote"] == "This approach requires spare capacity."
    for other, code in [(a, 422), (uuid4(), 404)]:
        with pytest.raises(HTTPException) as error:
            compare_designs(a, other, owner, db)
        assert error.value.status_code == code
    rows[0]["start_pos"] = 0
    result = design_pair(db,owner,sources)
    assert next(p for p in result["points"] if p["topic"]=="Kafka" and p["facet"]=="Role")["coverage"] == 1
