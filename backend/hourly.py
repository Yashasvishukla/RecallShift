"""Hourly comparisons. Run continuously, or pass --once from an external cron."""
import argparse
import hashlib
import json
import logging
from collections import defaultdict
from time import sleep, time

import psycopg

from .import_worker import scope, worker_connection
from .insights import witnesses

logger = logging.getLogger(__name__)


def index_reading(db, owner, source_id):
    key = owner, source_id
    passages = db.execute("""SELECT ordinal,passage FROM source_chunks
        WHERE owner=%s AND source_id=%s ORDER BY ordinal""", key).fetchall()
    mentions = defaultdict(set)
    for row in db.execute("""SELECT DISTINCT ordinal,technology FROM technology_contexts
            WHERE owner=%s AND source_id=%s""", key):
        mentions[row["ordinal"]].add(row["technology"])
    # Look beyond the single excerpt chosen for display. Two sources can
    # share their introduction and differ on a setting much later.
    facts = defaultdict(list)
    conflicts = {}
    fallback = {}
    for row in db.execute("""SELECT DISTINCT ON (topic,facet) topic,facet,choice,ordinal,
            quote_start-c.start_offset AS lo,quote_end-c.start_offset AS hi,
            min(choice) OVER w <> max(choice) OVER w AS conflicting
        FROM design_facts JOIN source_chunks c USING(owner,source_id,ordinal)
        WHERE owner=%s AND source_id=%s WINDOW w AS (PARTITION BY topic,facet)
        ORDER BY topic,facet,context_rank DESC,quote_end-quote_start,ordinal,quote_start""", key):
        name = row["topic"].casefold()
        span = name, row["topic"], row["ordinal"], row["lo"], row["hi"]
        if row["conflicting"]:
            conflicts[name] = (*span, None)
            continue
        facts[name].append((row["facet"], row["choice"]))
        fallback.setdefault(name, (*span, b""))
    contexts = {item[0]: item for item in witnesses(passages, mentions, conflicts)}
    changed = set()
    for name, item in (conflicts | fallback | contexts).items():
        *span, excerpt = item
        signature = None if excerpt is None else hashlib.sha256(excerpt + json.dumps(facts[name]).encode()).digest()
        # The owner lock serializes this test with all other inbox writes.
        result = db.execute("""INSERT INTO reading_contexts AS r
                (owner,source_id,topic_key,topic,ordinal,start_pos,end_pos,signature)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (owner,topic_key,source_id) DO UPDATE SET
                    (topic,ordinal,start_pos,end_pos,signature)=
                    (excluded.topic,excluded.ordinal,excluded.start_pos,excluded.end_pos,excluded.signature)
                RETURNING NOT EXISTS (SELECT 1 FROM reading_contexts prev
                    WHERE (prev.owner,prev.topic_key,prev.signature)=(r.owner,r.topic_key,r.signature)
                    AND prev.source_id<>r.source_id) AS novel""", (*key, *span, signature)).fetchone()
        if signature is not None and result["novel"]:
            changed.add(name)
    return changed


def process_owner(db, owner):
    # Serialize the entire learner's batch, including two new readings in the
    # same hour. Work, notifications and completion commit or roll back together.
    with db.transaction():
        if not db.execute("SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0)) AS locked",
                          (f"hourly-insights:{owner}",)).fetchone()["locked"]:
            return 0
        scope(db, owner)
        jobs = db.execute("""SELECT j.source_id,j.insight_due_at='-infinity' AS baseline,j.design_backfill
            FROM import_jobs j JOIN sources s ON (s.owner,s.id)=(j.owner,j.source_id)
            WHERE j.owner=%s AND j.insight_due_at<=now() AND (j.status='ready' OR j.reindex_only)
            ORDER BY j.insight_due_at,s.created_at,j.source_id FOR UPDATE OF j""", (owner,)).fetchall()
        if any(job["design_backfill"] for job in jobs):
            # Wait for conflict checks on older readings before consuming new work.
            return 0
        changed = set()
        for job in jobs:
            topics = index_reading(db, owner, job["source_id"])
            if not job["baseline"]:
                changed.update(topics)
        if changed:
            db.execute("""INSERT INTO reading_insights(owner,topic_key)
                SELECT owner,topic_key FROM reading_contexts WHERE owner=%s AND topic_key=ANY(%s)
                GROUP BY owner,topic_key HAVING count(DISTINCT signature)>=2
                ON CONFLICT (owner,topic_key) DO UPDATE
                SET id=excluded.id, updated_at=excluded.updated_at, read_at=NULL""", (owner, sorted(changed)))
        if jobs:
            db.execute("UPDATE import_jobs SET insight_due_at=NULL WHERE owner=%s AND source_id=ANY(%s::uuid[])",
                       (owner, [job["source_id"] for job in jobs]))
        return len(jobs)


def run_due(db):
    owners = db.execute("""SELECT DISTINCT owner FROM import_jobs
        WHERE insight_due_at<=now() AND (status='ready' OR reindex_only) AND NOT design_backfill""").fetchall()
    failed = False
    for row in owners:
        try:
            process_owner(db, row["owner"])
        except Exception:
            # Do not log saved material, SQL parameters or account identifiers.
            logger.error("A comparison batch failed. Its readings remain pending.")
            failed = True
    return not failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            with worker_connection() as db:
                success = run_due(db)
        except psycopg.Error:
            success = False
            logger.error("Could not reach the comparison queue.")
        if args.once:
            return 0 if success else 1
        # Also check for missed deadlines on startup. Only previously due
        # work is eligible on a retry, even if the service is restarted.
        until_hour = 3600 - time() % 3600
        sleep(until_hour if success else min(60, until_hour))


if __name__ == "__main__":
    raise SystemExit(main())
