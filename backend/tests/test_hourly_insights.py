from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest

from backend import hourly, import_worker, reading
from backend.insights import split_context, subject_of, witnesses
from backend.tests.test_knowledge_comparison import learner, save
from backend.tests.test_source_grounding import database, process


ORDER = ("During peak traffic, checkout uses Apache Kafka to buffer order events "
         "because inventory workers drain them slowly.")
FEED = "The feed uses Kafka for fan-out so that subscribers can consume events independently."
REPLAY = "Kafka is used to replay archived transactions."
PATH = "/reading/insights"


def account():
    client, _, _ = learner()
    return client, UUID(client.get("/me").json()["id"])


def make_due(owner, baseline=False):
    with import_worker.worker_connection() as db:
        db.execute("""UPDATE import_jobs SET insight_due_at=CASE WHEN %s THEN '-infinity'::timestamptz
                   ELSE now()-interval '2 hours' END WHERE owner=%s AND insight_due_at IS NOT NULL""",
                   (baseline, owner))


def run(owner):
    with import_worker.worker_connection() as db:
        return hourly.process_owner(db, owner)


def inbox(client):
    return client.get(PATH).raise_for_status().json()["items"]


def test_incremental_hourly_match_against_history_and_stale_acknowledgement():
    client, owner = account()
    other, private = account()
    a = save(client, "Checkout", ORDER)
    save(other, "Someone else's feed", FEED)
    make_due(owner)
    make_due(private)
    with import_worker.worker_connection() as db:
        assert hourly.run_due(db)
    assert inbox(client) == inbox(other) == []
    b = save(client, "Updates", FEED)
    with import_worker.worker_connection() as db:
        assert db.execute("""SELECT insight_due_at=date_trunc('hour',now())+interval '1 hour' AS ok
                FROM import_jobs WHERE owner=%s AND source_id=%s""", (owner, b)).fetchone()["ok"]
    assert run(owner) == 0
    assert inbox(client) == []
    make_due(owner)
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(run, [owner, owner])) == [0, 1]
    item, = inbox(client)
    assert item["topic"] == "Kafka"
    assert item["read_at"] is None
    assert client.get(PATH + "/unread").json() == {"unread": 1}
    assert other.get(PATH + "/unread").json() == {"unread": 0}
    assert {c["source_id"]: c["quote"] for c in item["contexts"]} == {a: ORDER, b: FEED}
    feed, order = item["contexts"]
    assert order["situation"] == "During peak traffic,"
    assert order["explanation"] == "because inventory workers drain them slowly."
    assert feed["label"] == "Purpose" and feed["explanation"].startswith("so that")
    ack = PATH + "/" + item["id"] + "/read"
    assert other.post(ack).status_code == 404
    read = client.post(ack).raise_for_status().json()
    assert client.post(ack).json() == read
    assert client.get(PATH + "/unread").json() == {"unread": 0}
    save(client, "Copied feed", FEED)
    save(client, "Unrelated", "A different chapter describes the tides.")
    make_due(owner)
    assert run(owner) == 2
    assert inbox(client)[0]["read_at"] == read["read_at"]
    save(client, "Reconstruction", REPLAY)
    make_due(owner)
    assert run(owner) == 1
    updated, = inbox(client)
    assert len(updated["contexts"]) == 3 and updated["id"] != item["id"]
    assert client.post(ack).status_code == 404
    assert client.get(PATH + "/unread").json() == {"unread": 1}
    assert inbox(other) == []


def test_backfill_is_silent_and_new_readings_work_outside_software(monkeypatch):
    client, owner = account()
    save(client, "Vocabulary", "Teachers use spaced repetition to revisit vocabulary.")
    save(client, "Ear training", "Musicians use spaced repetition to practice identifying intervals.")
    make_due(owner, baseline=True)
    assert run(owner) == 2 and not inbox(client)
    save(client, "Maps", "Students use spaced repetition for geography quizzes.")
    make_due(owner)
    original = hourly.index_reading

    def interrupted(*args):
        original(*args)
        raise RuntimeError("simulated interruption")

    with monkeypatch.context() as patch:
        patch.setattr(hourly, "index_reading", interrupted)
        with pytest.raises(RuntimeError):
            run(owner)
    assert not inbox(client)
    assert run(owner) == 1 and run(owner) == 0
    item, = inbox(client)
    assert item["topic"] == "spaced repetition" and len(item["contexts"]) == 3


def test_url_digest_is_available_before_indexing_and_hourly_work_requires_ready(monkeypatch):
    client, owner = account()
    save(client, "Updates", FEED)
    article = ORDER + " Workers must preserve order. For example, customers see each confirmation once."
    monkeypatch.setattr(import_worker, "fetch_page", lambda url: (
        article, url, b"<article><h1>Order processing</h1></article>"))
    path = client.post("/sources", json={"kind": "url", "url": "https://example.org/orders",
                                         "id": str(uuid4())}).json()["status_url"]
    process(1)
    digest = client.get(path + "/digest").json()
    assert digest["title"] == "Order processing"
    card = next(q for q in digest["questions"] if q["answer"] == ORDER)
    assert card["cue"] == "During peak traffic" and "Kafka" not in card["question"]
    assert all(c["answer"] in article for c in digest["questions"])
    assert "Examples" in {s["heading"] for s in digest["brief"]["sections"]}
    make_due(owner)
    assert run(owner) == 1 and not inbox(client)
    process(1)
    make_due(owner)
    assert run(owner) == 1
    item, = inbox(client)
    assert item["contexts"][0]["quote"] == ORDER
    assert item["contexts"][0]["kind"] == "url"
    with import_worker.worker_connection() as db:
        db.execute("""UPDATE import_jobs SET status='running',reindex_only=true
            WHERE owner=%s AND source_id=%s""", (owner, path.split("/")[-1]))
        db.execute("UPDATE import_jobs SET status='ready' WHERE owner=%s", (owner,))
    make_due(owner)
    assert run(owner) == 0


@pytest.mark.parametrize("text", [
    "We could use Kafka for archiving.", "We previously used Kafka for analytics.", "Kafka cannot buffer messages.",
    "We don't use Kafka to publish updates.", "Kafka is listed among the dependencies.",
    "The team uses Kafka as a broker. This was rejected.", "The team uses Kafka or Redis for job delivery.",
    "The proposal uses Kafka as a broker.", "We used to use Kafka for replay.",
    "We use Kafka and Redis for the service.", "Python is a constrictor that hunts mice.",
    "The stack includes Kafka and Redis.", "Could we use Kafka as a buffer?",
])
def test_weak_or_misleading_links_are_suppressed(text):
    assert subject_of(text, {"Kafka", "Redis", "Python"}) is None


def test_full_evidence_conflicts_qualifications_and_late_occurrences():
    client, owner = account()
    save(client, "Session storage", "Redis stores sessions in a hash. Each key expires after 60 seconds.")
    save(client, "Inconsistent", "Redis stores profiles in a list. Redis stores profiles in a hash.")
    save(client, "Old", "Redis stores sessions in a string. This was rejected.")
    save(client, "Repeated claim", "Redis stores sessions in a hash. Each key expires after 1 minute.")
    make_due(owner)
    run(owner)
    assert not inbox(client)
    text = "Redis stores holds in a sorted set. Each key expires after five minutes."
    save(client, "Reservations", ("Introduction to reservations. " * 500) + "\n\n" + text)
    make_due(owner)
    run(owner)
    item, = inbox(client)
    left, right = item["contexts"]
    assert left["ordinal"] > 6 and left["quote"] == text and left["explanation"] == ""
    assert right["title"] == "Session storage"
    assert witnesses([{"ordinal": 0, "passage": "Kafka buffers order events."},
                      {"ordinal": 1, "passage": "This was rejected."}], {0: {"Kafka"}}, set()) == []


def test_cues_and_contexts_keep_exact_feedback_and_separate_purpose_from_reason():
    quotes = [ORDER, FEED, REPLAY, "Workers retry only when events are idempotent.",
              "Consumers use Kafka to replay records.", "The gateway uses Kafka as a buffer."]
    cards = reading.recall_cards([{"quote": quote} for quote in quotes], 0)
    assert len(cards) == len(quotes)
    for card in cards:
        assert card["answer"] in quotes and card["answer"] not in card["cue"]
    for quote in quotes:
        parts = split_context(quote)
        assert " ".join(filter(None, [parts["situation"], parts["statement"], parts["explanation"]])) == quote
    assert split_context(quotes[-1])["label"] is None
    assert split_context(REPLAY)["label"] == "Purpose"


def test_article_questions_cover_lead_limitation_and_terms_without_link_headings():
    lead = "The relay makes it possible to exchange signed receipts between shops."
    impact = "The relay doesn't support offline delivery. As a result, both shops need connectivity."
    term = "Delivery window — The period during which a receipt can be sent."
    follow = "In retries, it is shorter than the original window."
    nav = "Writing relay client applications"
    text = "\n\n".join([lead, nav, impact, term + " " + follow])
    excerpts = reading.highlights([{"ordinal": 0, "passage": text}], "The relay")
    cards = reading.recall_cards(excerpts, 0)
    assert [(c["cue"], c["answer"]) for c in cards] == [
        ("The relay", lead), ("The relay", impact), ("Delivery window", term + " " + follow)]
    assert cards[0]["question"] != cards[1]["question"]
    assert all(nav not in item["quote"] for item in excerpts)


@pytest.mark.parametrize(("quote", "topic"), [
    ("The service sends updates to clients via WebSocket connections.", "WebSocket"),
    ("New subscribers read from Kafka to rebuild a view.", "Kafka"),
    ("Kafka serves as an immutable log of payments.", "Kafka"),
    ("Bakers use fermentation to develop flavor.", "fermentation"),
    ("The team can use Kafka to stream events.", None),
    ("Kafka streams activity to analytics workers.", "Kafka"),
    ("Order events are mentioned in the introduction to Kafka.", None),
])
def test_context_uses_the_right_subject(quote, topic):
    assert subject_of(quote, {"Kafka", "WebSocket"}) == topic
