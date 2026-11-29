import logging
import os
from signal import SIGINT, SIGTERM, signal
from threading import Event
from time import monotonic
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .candidates import add_candidate
from .extraction import grok_model, propose, run_extraction
from .embeddings import VERSION, EmbeddingUnavailable, embed
from .operations import emit
from .parsing import ImportFailure, chunks, fetch_page, pdf_pages

MAX_ATTEMPTS = 3
LEASE_SECONDS = 180
INDEX_BATCH_SIZE = 2
INDEX_BATCH_TIMEOUT = 75
DAILY_GENERATIONS = 20
logger = logging.getLogger(__name__)


def worker_connection():
    return psycopg.connect(os.environ["WORKER_DATABASE_URL"], autocommit=True, row_factory=dict_row,
                           options="-c timezone=UTC")


def scope(db, owner):
    db.execute("SELECT set_config('app.owner',%s,true)", (str(owner),))


def claim(db):
    with db.transaction():
        job = db.execute("""SELECT owner,source_id,stage,attempts,
            extract(epoch FROM now()-available_at)::double precision AS wait_seconds FROM import_jobs
            WHERE status IN ('queued','running') AND available_at<=now()
            ORDER BY available_at,source_id FOR UPDATE SKIP LOCKED LIMIT 1""").fetchone()
        if not job:
            return None
        key = (job["owner"], job["source_id"])
        if job["attempts"] >= MAX_ATTEMPTS:
            db.execute("""UPDATE import_jobs SET status='failed',token=NULL,version=version+1,
                message='The worker stopped repeatedly. Retry this import.'
                WHERE owner=%s AND source_id=%s""", key)
            return {}
        job["token"] = uuid4()
        job["attempts"] += 1
        db.execute("""UPDATE import_jobs SET status='running', token=%s, attempts=%s, message=NULL,
            available_at=now()+make_interval(secs=>%s),version=version+1
            WHERE owner=%s AND source_id=%s""", (job["token"], job["attempts"], LEASE_SECONDS, *key))
        return job


def still_leased(db, key, token):
    return db.execute("""SELECT 1 FROM import_jobs WHERE owner=%s AND source_id=%s AND token=%s
        AND status='running' AND available_at>clock_timestamp() FOR UPDATE""", (*key, token)).fetchone()


def parse_source(data):
    final_url = original = None
    if data["kind"] == "url":
        text, final_url, original = fetch_page(data["location"])
        pages = [text]
    elif data["kind"] == "pdf":
        pages = pdf_pages(data["blob"])
    else:
        pages = [data["passage"]]
    return list(chunks(pages)), final_url, original


def save_parsed(db, key, parsed):
    passages, final_url, original = parsed
    with db.cursor() as cursor:
        cursor.executemany("""INSERT INTO source_chunks(owner,source_id,ordinal,page,start_offset,end_offset,passage)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            [(*key, index, *row) for index, row in enumerate(passages)])
    if final_url:
        db.execute("""UPDATE source_imports SET final_url=%s,blob=%s WHERE owner=%s AND source_id=%s""",
                   (final_url, original, *key))


def build_embeddings(passages):
    if not passages:
        return []
    try:
        vectors = embed([row["passage"] for row in passages], timeout=INDEX_BATCH_TIMEOUT)
    except EmbeddingUnavailable:
        raise ImportFailure("Semantic indexing is unavailable. Keyword search is ready. Retry to add semantic search.",
                            retry=True) from None
    if vectors is None:
        return None
    return list(zip((row["ordinal"] for row in passages), vectors, strict=True))


def save_embeddings(db, key, rows):
    if rows:
        with db.cursor() as cursor:
            cursor.executemany("""UPDATE source_chunks SET embedding=%s::vector,embedding_version=%s
                WHERE owner=%s AND source_id=%s AND ordinal=%s""",
                [(vector, VERSION, *key, ordinal) for ordinal, vector in rows])


def generation_state(db, key):
    return db.execute("""SELECT i.generate,i.generation,
        l.ai_processing AND l.ai_consent_version=i.consent_version AS allowed
        FROM source_imports i JOIN learners l ON l.id=i.owner
        WHERE i.owner=%s AND i.source_id=%s FOR SHARE OF l""", key).fetchone()


def extract(db, key, token, passages):
    with db.transaction():
        scope(db, key[0])
        if not still_leased(db, key, token):
            return None, None
        state = generation_state(db, key)
    if not state["generate"]:
        return None, None
    if not state["allowed"]:
        return None, "AI permission changed. You can write your own practice question."

    def load_or_generate(inputs):
        with db.transaction():
            scope(db, key[0])
            if not still_leased(db, key, token):
                return {}
            state = generation_state(db, key)
            if not state["allowed"]:
                return {}
            if state["generation"] is not None:
                return state["generation"]
            model, secret = grok_model()
            if not model or not secret:
                raise ImportFailure("Grok is unavailable on this server. You can write your own practice question.")
            usage = db.execute("""INSERT INTO generation_usage(owner,day,calls) VALUES (%s,CURRENT_DATE,1)
                ON CONFLICT (owner,day) DO UPDATE SET calls=generation_usage.calls+1
                WHERE generation_usage.calls<%s RETURNING calls""", (key[0], DAILY_GENERATIONS)).fetchone()
            if usage is None:
                raise ImportFailure("Today's AI allowance is used. Retry tomorrow or write your own question.")
        payload = propose(inputs, model, secret)
        payload["ordinals"] = [row["ordinal"] for row in inputs]
        with db.transaction():
            scope(db, key[0])
            if not still_leased(db, key, token) or not generation_state(db, key)["allowed"]:
                return {}
            db.execute("UPDATE source_imports SET generation=%s WHERE owner=%s AND source_id=%s",
                       (Jsonb(payload), *key))
        return payload

    result = run_extraction(passages, load_or_generate)
    if not result["verified"]:
        return result, "No supported suggestions were found. You can write your own practice question."
    return result, None


def save_extracted(db, key, result):
    message = None
    if result and result["raw"]:
        if generation_state(db, key)["allowed"]:
            passages = {row["ordinal"]: row for row in result["passages"]}
            for proposal in result["verified"]:
                add_candidate(db, key, proposal, passages[proposal.ordinal], origin="grok",
                              model=result["raw"]["model"], pipeline=result["raw"]["pipeline"])
        else:
            message = "AI permission changed. You can write your own practice question."
    db.execute("UPDATE source_imports SET generation=NULL WHERE owner=%s AND source_id=%s", key)
    return message


def process_one(db):
    job = claim(db)
    if not job:
        return job is not None
    key = (job["owner"], job["source_id"])
    stage = job["stage"]
    started = monotonic()
    failure = None
    message = None
    try:
        with db.transaction():
            scope(db, job["owner"])
            if not still_leased(db, key, job["token"]):
                return True
            if stage == "parse":
                data = db.execute("""SELECT s.kind,s.passage,i.location,i.blob FROM sources s
                    JOIN source_imports i ON (s.owner,s.id)=(i.owner,i.source_id)
                    WHERE (s.owner,s.id)=(%s,%s)""", key).fetchone()
            elif stage == "embed":
                # Store each batch before yielding the job so retries only see unfinished passages.
                data = db.execute("""SELECT ordinal,passage FROM source_chunks
                    WHERE owner=%s AND source_id=%s
                        AND (embedding IS NULL OR embedding_version IS DISTINCT FROM %s)
                    ORDER BY ordinal LIMIT %s""", (*key, VERSION, INDEX_BATCH_SIZE + 1)).fetchall()
                generate = db.execute("""SELECT generate FROM source_imports
                    WHERE owner=%s AND source_id=%s""", key).fetchone()["generate"]
            else:
                data = db.execute("""SELECT c.ordinal,c.passage,c.start_offset,s.version AS source_version
                    FROM source_chunks c JOIN sources s ON (c.owner,c.source_id)=(s.owner,s.id)
                    WHERE c.owner=%s AND c.source_id=%s ORDER BY c.ordinal""", key).fetchall()
        if stage == "parse":
            result = parse_source(data)
            save, next_stage = save_parsed, "embed"
        elif stage == "embed":
            result = build_embeddings(data[:INDEX_BATCH_SIZE])
            save, next_stage = save_embeddings, "extract" if generate else "done"
            if result is None:
                message = "Keyword search is ready. Semantic indexing is disabled on this server."
            elif len(data) > INDEX_BATCH_SIZE:
                next_stage = "embed"
        else:
            result, message = extract(db, key, job["token"], data)
            save, next_stage = save_extracted, "done"
    except psycopg.Error:
        raise
    except ImportFailure as error:
        failure = error
    except Exception:
        logger.error("Import stage %s stopped unexpectedly", job["stage"])
        failure = ImportFailure("Processing stopped unexpectedly. Retry this import.", retry=True)
    with db.transaction():
        scope(db, job["owner"])
        if not still_leased(db, key, job["token"]):
            return True
        if failure:
            retry = failure.retry and job["attempts"] < MAX_ATTEMPTS
            outcome = "retry" if retry else "failed"
            db.execute("""UPDATE import_jobs SET status=%s, message=%s, token=NULL,version=version+1,
                available_at=now()+make_interval(secs=>%s) WHERE owner=%s AND source_id=%s""",
                ("queued" if retry else "failed", str(failure), 2**job["attempts"], *key))
        else:
            message = save(db, key, result) or message
            outcome = "ready" if next_stage == "done" else "advanced"
            db.execute("""UPDATE import_jobs SET stage=%s,status=%s,attempts=0,token=NULL,
                available_at=now(),version=version+1,message=%s WHERE owner=%s AND source_id=%s""",
                (next_stage, "ready" if next_stage == "done" else "queued", message, *key))
    emit(logger, "import_stage", stage=stage, outcome=outcome, attempt=job["attempts"],
         queue_wait_seconds=round(job["wait_seconds"], 3),
         elapsed_ms=round((monotonic() - started) * 1000, 2))
    return True


def report_queue(db):
    queue = db.execute("""SELECT count(*) FILTER (WHERE status='queued') AS queued,
        count(*) FILTER (WHERE status='running') AS running,
        coalesce(extract(epoch FROM now()-min(available_at) FILTER (WHERE available_at<=now())),
                 0)::double precision AS oldest_dispatchable_seconds
        FROM import_jobs WHERE status IN ('queued','running')""").fetchone()
    emit(logger, "import_queue", **queue)


def main():
    logging.basicConfig(level=logging.INFO)
    stopping = Event()
    for signum in (SIGINT, SIGTERM):
        signal(signum, lambda *_: stopping.set())
    next_report = 0
    while not stopping.is_set():
        try:
            with worker_connection() as db:
                while not stopping.is_set():
                    if monotonic() >= next_report:
                        report_queue(db)
                        next_report = monotonic() + 30
                    if not process_one(db):
                        stopping.wait(1)
        except psycopg.Error:
            logger.error("Import worker could not complete a database operation. Reconnecting.")
            stopping.wait(3)


if __name__ == "__main__":
    main()
