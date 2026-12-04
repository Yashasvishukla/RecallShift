import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from backend import planning
from backend.tests.test_daily_practice import attempt, change, database, learner, session


def concept(client, title, quote):
    id = str(uuid4())
    client.post("/sources", json={"id": id, "title": title, "passage": quote}).raise_for_status()
    client.post(f"/sources/{id}/decisions", json={
        "version": 1, "decision": "approved", "prompt": f"Explain {title}.", "reference": quote,
    }).raise_for_status()
    return id


def comparison(left, right):
    return {"left_id": left, "right_id": right, "kind": "contrasts_with",
            "rationale": "One orders keys, the other maps terms to documents.",
            "boundary": "A hybrid workload may need both indexes.",
            "comparison": {
                "left": {"mechanism": "Ordered keys", "workload": "Ranges", "maintenance": "Key updates"},
                "right": {"mechanism": "Posting lists", "workload": "Term lookup", "maintenance": "Term updates"},
                "scenarios": [
                    {"prompt": "A catalogue needs prices between $20 and $40. Choose and justify an index.",
                     "mechanism": "B-tree", "rationale": "Price matches form a contiguous interval.",
                     "reversal": "Switch if the frequent request becomes term lookup."},
                    {"prompt": "A support portal needs all articles containing a keyword. What index fits?",
                     "mechanism": "Inverted index", "rationale": "Postings enumerate articles for each term.",
                     "reversal": "Reconsider for an ordered range over a timestamp."},
                ],
            }}


def decision(client, id, status, version):
    return client.post(f"/connections/{id}/decision", json={"decision": status, "version": version})


def set_due(owner, id, minutes):
    instant = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("SELECT set_config('app.owner',%s,true)", (owner,))
        db.execute("UPDATE items SET due_at=%s WHERE owner=%s AND id=%s", (instant, owner, id))


def test_phase_two_queue_can_resume_without_mode_metadata():
    client, _, _ = learner()
    owner = client.get("/me").json()["id"]
    id = concept(client, "Legacy concept", "A source saved before the Phase 3 migration.")
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("SELECT set_config('app.owner',%s,true)", (owner,))
        queued = db.execute("INSERT INTO sessions(owner,queue,status) VALUES (%s,%s,'paused') RETURNING id",
                            (owner, Jsonb([{"id": id, "revision": 0}]))).fetchone()[0]
    path = session(client)
    assert path == f"/sessions/{queued}"
    assert change(client, path, "resume")["question"]["mode"] == "recall"
    shown = change(client, path, "reveal", "A legacy answer")
    client.post(path + "/attempts", json=attempt(shown, "Good")).raise_for_status()
    assert client.get("/history").json()[0]["practice_mode"] == "recall"


def test_private_connections_keep_direction_and_suppress_dismissed_duplicates():
    client, _, _ = learner()
    other, _, _ = learner()
    quote = "Database indexes use keys to locate matching records."
    left = concept(client, "Database B-tree index", quote)
    right = concept(client, "Database inverted index", quote + " Term keys map to records.")
    body = comparison(left, right)
    foreign = concept(other, "Other owner", quote)

    assert client.post("/connections", json={**body, "right_id": foreign}).status_code == 404
    assert client.post("/connections", json={**body, "right_id": left}).status_code == 422
    related = f"/concepts/{left}/related?kind=contrasts_with"
    assert [row["id"] for row in client.get(related).json()] == [right]
    edge = client.post("/connections", json=body).raise_for_status().json()
    assert edge["left"]["quote"] == quote and edge["left"]["source_version"] == 1
    assert "scenarios" not in edge["comparison"]
    id = edge["id"]
    assert other.get(f"/connections/{id}").status_code == 404
    assert other.get(f"/connections?concept={left}").status_code == 404
    assert decision(other, id, "approved", 1).status_code == 404

    for _ in range(2):
        assert decision(client, id, "dismissed", 1).raise_for_status().json()["decision"] == "dismissed"
    reversed_edge = client.post("/connections", json=comparison(right, left)).raise_for_status().json()
    assert reversed_edge["id"] == id and reversed_edge["decision"] == "dismissed"
    assert client.get(related).json() == []
    assert decision(client, id, "approved", 2).status_code == 409
    assert client.get("/revision/plan").json()["due_count"] == 2
    assert decision(client, id, "suggested", 2).raise_for_status().json()["version"] == 3
    for _ in range(2):
        assert decision(client, id, "approved", 3).raise_for_status().json()["version"] == 4
    assert client.get("/revision/plan").json()["due_count"] == 3
    assert [row["id"] for row in client.get(f"/connections?decision=approved&concept={right}").json()["items"]] == [id]

    directed = {"kind": "uses", "rationale": "One uses the other.", "boundary": "Some workloads vary."}
    first = client.post("/connections", json={**directed, "left_id": left, "right_id": right}).raise_for_status().json()
    second = client.post("/connections", json={**directed, "left_id": right, "right_id": left}).raise_for_status().json()
    assert first["id"] != second["id"]


def test_failed_connection_replay_and_capped_transfer_priority():
    client, _, _ = learner()
    owner = client.get("/me").json()["id"]
    left = concept(client, "B-tree", "B-trees order keys for contiguous range scans.")
    right = concept(client, "Inverted index", "Inverted indexes map terms to posting lists.")
    body = comparison(left, right)
    id = client.post("/connections", json=body).raise_for_status().json()["id"]
    decision(client, id, "approved", 1).raise_for_status()
    path = session(client)
    for endpoint in (left, right):
        question = client.get(path).json()["question"]
        assert question["id"] == endpoint and question["mode"] == "recall"
        shown = change(client, path, "reveal", "An unaided explanation")
        client.post(path + "/attempts", json=attempt(shown, "Easy")).raise_for_status()
    question = client.get(path).json()["question"]
    assert question["mode"] == "connect" and question["reference"] is None and question["evidence"] == []
    edge_item = question["id"]
    shown = change(client, path, "miss")
    assert [item["source_id"] for item in shown["question"]["evidence"]] == [left, right]
    payload = attempt(shown, "Again")
    first = client.post(path + "/attempts", json=payload).raise_for_status().json()
    assert client.post(path + "/attempts", json=payload).raise_for_status().json() == first
    history = client.get("/history").json()
    assert [(row["practice_mode"], row["rating"]) for row in history] == [
        ("connect", "Again"), ("recall", "Easy"), ("recall", "Easy"),
    ]
    assert history[0]["connection_id"] == id
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("SELECT set_config('app.owner',%s,true)", (owner,))
        for row in history[1:]:
            due = db.execute("SELECT due_at FROM items WHERE owner=%s AND id=%s",
                             (owner, row["item_id"])).fetchone()[0]
            assert due == datetime.fromisoformat(row["due_at"])

    for i in range(5):
        id_due = concept(client, f"Due concept {i}", f"Due passage {i}")
        set_due(owner, id_due, -1500 if i == 0 else -50 + i)
    set_due(owner, edge_item, -1)
    client.put("/me", json={"budget": 5, "timezone": "UTC"}).raise_for_status()
    plan = client.get("/revision/plan").json()
    assert plan["policy"] == planning.POLICY and plan["displaced_due"] == 1 and len(plan["items"]) == 5
    assert plan["items"][0]["reason"] == "Overdue recall"
    promoted = next(item for item in plan["items"] if item["id"] == edge_item)
    assert (promoted["id"], promoted["mode"]) == (edge_item, "apply")
    assert "Previously missed" in promoted["reason"]

    path = session(client)
    for item in plan["items"]:
        if item["id"] == edge_item:
            break
        shown = change(client, path, "reveal", "A mechanism for a recall question")
        client.post(path + "/attempts", json=attempt(shown, "Easy")).raise_for_status()
    question = client.get(path).json()["question"]
    assert question["prompt"] == body["comparison"]["scenarios"][0]["prompt"]
    assert question["reference"] is None
    shown = change(client, path, "reveal", "Use ordered keys for prices in the range.")
    assert "Reversal condition:" in shown["question"]["reference"]
    client.post(path + "/attempts", json=attempt(shown, "Good")).raise_for_status()
    applied = client.get("/history").json()[0]
    assert applied["prompt"] == question["prompt"] and applied["practice_mode"] == "apply"
    assert applied["scenario_index"] == 0
    set_due(owner, edge_item, -60)
    assert next(item for item in client.get("/revision/plan").json()["items"] if item["id"] == edge_item)["scenario"] == 1
    decision(client, id, "suggested", 2).raise_for_status()
    assert edge_item not in {row["id"] for row in client.get("/revision/plan").json()["items"]}


def test_shared_stack_schedules_source_backed_transfer_after_recall(monkeypatch):
    client, _, _ = learner()
    other, _, _ = learner()
    owner = client.get("/me").json()["id"]
    left = concept(client, "Cache misses", "Redis holds hot keys while Postgres stores durable product records.")
    right = concept(client, "Event ingestion", "Redis buffers incoming events and PostgreSQL keeps the final batch.")
    concept(other, "Different learner", "Redis tracks session expiration and PostgreSQL stores accounts.")

    edges = client.get("/connections?decision=approved").json()["items"]
    assert len(edges) == 1 and edges[0]["kind"] == "shared_technology"
    assert edges[0]["matched_terms"] == ["PostgreSQL", "Redis"]
    edge = edges[0]["id"]
    assert client.get(f"/connections?decision=approved&concept={right}").json()["items"] == edges
    assert other.get(f"/connections/{edge}").status_code == 404
    assert other.get("/connections?decision=approved").json()["items"] == []
    assert client.get("/revision/plan").json()["due_count"] == 2

    path = session(client)
    recalls = {}
    for endpoint in (left, right):
        shown = change(client, path, "reveal", "A recalled explanation")
        assert shown["question"]["id"] == endpoint
        recalls[endpoint] = client.post(path + "/attempts", json=attempt(shown, "Easy")).raise_for_status().json()
    last_review = datetime.fromisoformat(client.get("/history").json()[0]["reviewed_at"])
    waiting = client.get("/revision/plan").json()
    assert waiting["due_count"] == 0
    assert datetime.fromisoformat(waiting["next_due"]) == last_review + timedelta(days=1)

    monkeypatch.setattr(planning, "TRANSFER_DELAY", timedelta())
    transfer = client.get("/revision/plan").json()["items"]
    assert len(transfer) == 1 and transfer[0]["mode"] == "apply" and transfer[0]["scenario"] == 0
    item_id = transfer[0]["id"]
    path = session(client)
    question = client.get(path).json()["question"]
    assert "PostgreSQL and Redis" in question["prompt"] and question["reference"] is None
    assert not question["evidence"] and "hot keys" not in question["prompt"]
    shown = change(client, path, "miss")
    assert "hot keys" in shown["question"]["reference"] and "final batch" in shown["question"]["reference"]
    assert {source["source_id"] for source in shown["question"]["evidence"]} == {left, right}
    client.post(path + "/attempts", json=attempt(shown, "Again")).raise_for_status()
    set_due(owner, item_id, -1)
    assert client.get("/revision/plan").json()["items"][0]["scenario"] == 0
    path = session(client)
    shown = change(client, path, "reveal", "The cache and event buffer serve different workloads.")
    client.post(path + "/attempts", json=attempt(shown, "Good")).raise_for_status()
    set_due(owner, item_id, -1)
    assert client.get("/revision/plan").json()["items"][0]["scenario"] == 1
    path = session(client)
    next_question = client.get(path).json()["question"]
    assert [context["title"] for context in next_question["contexts"]] == ["Event ingestion", "Cache misses"]
    change(client, path, "pause", "A draft on a discarded connection.")
    decision(client, edge, "dismissed", 1).raise_for_status()
    saved = client.get(path).json()
    assert saved["status"] == "complete" and saved["answer"] == ""
    assert client.get("/revision/plan").json()["items"] == []
    assert client.get("/connections?decision=approved").json()["items"] == []
    for endpoint, receipt in recalls.items():
        assert client.get(f"/sources/{endpoint}").json()["due_at"] == receipt["due_at"]


def test_backfill_discovers_related_existing_concepts_once():
    client, _, _ = learner()
    owner = client.get("/me").json()["id"]
    left = concept(client, "Ordered reads", "Ordered indexes support efficient contiguous range scans.")
    # Simulate a concept that was approved before discovery was available.
    with psycopg.connect(os.environ["DATABASE_URL"]) as db:
        db.execute("SELECT set_config('app.owner',%s,true)", (owner,))
        right = uuid4()
        quote = "Contiguous range scans read ordered index keys sequentially."
        db.execute("INSERT INTO sources(owner,id,title,passage,decision) VALUES (%s,%s,%s,%s,'approved')",
                   (owner, right, "Sequential index reads", quote))
        db.execute("""INSERT INTO items(owner,id,source_id,prompt,reference,state,due_at)
            SELECT owner,%s,%s,'How are keys read?',%s,state,due_at FROM items WHERE owner=%s AND id=%s""",
            (right, right, quote, owner, left))
    for _ in range(2):
        edges = client.get("/connections").json()["items"]
        assert len(edges) == 1 and edges[0]["kind"] == "related_to"
    decision(client, edges[0]["id"], "approved", 1).raise_for_status()
    assert client.get("/revision/plan").json()["due_count"] == 2
