import logging
import os
from time import sleep
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .candidates import add_candidate
from .calendar import ensure_slot
from .contexts import schedule_source
from .design_comparisons import index_design_facts
from .extraction import propose, reserve_generation, run_extraction
from .provider_settings import configuration_issue, formatter_settings, provider_message
from .embeddings import VERSION, EmbeddingUnavailable, embed
from .parsing import ImportFailure, chunks, fetch_page, page_title, pdf_pages, store_chunks
from .reading import save_digest

MAX_ATTEMPTS = 3
LEASE_SECONDS = 180
INDEX_BATCH_SIZE = 2
INDEX_BATCH_TIMEOUT = 75
logger = logging.getLogger(__name__)


def worker_connection():
    return psycopg.connect(os.environ["WORKER_DATABASE_URL"], autocommit=True, row_factory=dict_row,
                           options="-c timezone=UTC")


def scope(db, owner):
    db.execute("SELECT set_config('app.owner',%s,true)", (str(owner),))


def claim(db):
    with db.transaction():
        job = db.execute("""SELECT owner,source_id,stage,attempts,reindex_only FROM import_jobs
            WHERE status IN ('queued','running') AND available_at<=now()
            ORDER BY available_at,source_id FOR UPDATE SKIP LOCKED LIMIT 1""").fetchone()
        if not job:
            legacy = db.execute("""SELECT owner,source_id FROM import_jobs WHERE design_backfill
                ORDER BY owner,source_id FOR UPDATE SKIP LOCKED LIMIT 1""").fetchone()
            if legacy:
                key = (legacy["owner"], legacy["source_id"])
                scope(db, key[0])
                passages = index_design_facts(db, key)
                if passages:
                    source = db.execute("SELECT title FROM sources WHERE owner=%s AND id=%s", key).fetchone()
                    save_digest(db, key, passages, source["title"])
                db.execute("UPDATE import_jobs SET design_backfill=false WHERE owner=%s AND source_id=%s", key)
                return {}
        if not job and os.getenv("QWEN_EMBEDDINGS_URL"):
            job = db.execute("""SELECT owner,source_id,'embed' AS stage,0 AS attempts,true AS reindex_only
                FROM import_jobs WHERE status='ready' AND available_at<=now()
                    AND (indexed_version IS NULL OR indexed_version<%s OR indexed_version>%s)
                ORDER BY available_at,source_id FOR UPDATE SKIP LOCKED LIMIT 1""", (VERSION, VERSION)).fetchone()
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
        db.execute("""UPDATE import_jobs SET stage=%s,reindex_only=%s,status='running', token=%s, attempts=%s, message=NULL,
            available_at=now()+make_interval(secs=>%s),version=version+1
            WHERE owner=%s AND source_id=%s""", (job["stage"], job["reindex_only"], job["token"], job["attempts"], LEASE_SECONDS, *key))
        return job


def still_leased(db, key, token):
    return db.execute("""SELECT 1 FROM import_jobs WHERE owner=%s AND source_id=%s AND token=%s
        AND status='running' AND available_at>clock_timestamp() FOR UPDATE""", (*key, token)).fetchone()


def parse_source(data):
    final_url = original = title = None
    if data["kind"] == "url":
        text, final_url, original = fetch_page(data["location"])
        if data["derive_title"]:
            title = page_title(original)
        pages = [text]
    elif data["kind"] == "pdf":
        pages = pdf_pages(data["blob"])
    else:
        pages = [data["passage"]]
    return list(chunks(pages)), final_url, original, title


def save_parsed(db, key, parsed):
    passages, final_url, original, title = parsed
    store_chunks(db, key, passages)
    source = db.execute("""SELECT s.title,i.schedule_contexts FROM source_imports i JOIN sources s
        ON (s.owner,s.id)=(i.owner,i.source_id) WHERE i.owner=%s AND i.source_id=%s""", key).fetchone()
    save_digest(db, key, [{"ordinal": i, "passage": row[3]} for i, row in enumerate(passages)], title or source["title"])
    ensure_slot(db, *key)
    if source["schedule_contexts"]:
        schedule_source(db, key)
    if final_url:
        db.execute("""UPDATE source_imports SET final_url=%s,blob=%s WHERE owner=%s AND source_id=%s""",
                   (final_url, original, *key))
    if title:
        db.execute("UPDATE sources SET title=%s WHERE owner=%s AND id=%s", (title, *key))


def build_embeddings(passages):
    if not passages:
        return []
    try:
        vectors = embed([f'{row["title"]}\n\n{row["passage"]}' for row in passages], timeout=INDEX_BATCH_TIMEOUT)
    except EmbeddingUnavailable:
        raise ImportFailure("Semantic indexing is unavailable. Keyword search is ready.", retry=True) from None
    if vectors is None:
        return None
    return list(zip((row["ordinal"] for row in passages), vectors, strict=True))


def save_embeddings(db, key, rows):
    if rows:
        with db.cursor() as cursor:
            cursor.executemany("""UPDATE source_chunks SET embedding=%s::vector,embedding_version=%s
                WHERE owner=%s AND source_id=%s AND ordinal=%s""",
                [(vector, VERSION, *key, ordinal) for ordinal, vector in rows])


def generation_state(db, key, config):
    return db.execute("""SELECT i.generate,i.generation,
        l.ai_processing AND l.brief_provider=%s AND l.ai_consent_version=i.consent_version AS allowed
        FROM source_imports i JOIN learners l ON l.id=i.owner
        WHERE i.owner=%s AND i.source_id=%s FOR SHARE OF l""", (config.provider, *key)).fetchone()


def extract(db, key, token, passages):
    config = formatter_settings()
    with db.transaction():
        scope(db, key[0])
        if not still_leased(db, key, token):
            return None, None
        state = generation_state(db, key, config)
    if not state["generate"]:
        return None, None
    if not state["allowed"]:
        return None, "AI access changed. The source is still available."

    def load_or_generate(inputs):
        with db.transaction():
            scope(db, key[0])
            if not still_leased(db, key, token):
                return {}
            state = generation_state(db, key, config)
            if not state["allowed"]:
                return {}
            if state["generation"] is not None:
                return state["generation"]
            if issue := configuration_issue(config):
                raise ImportFailure(provider_message(config, issue))
            if reserve_generation(db, key[0]) is None:
                raise ImportFailure("Today's AI allowance is used. You can retry tomorrow.")
        payload = propose(inputs, config)
        payload["ordinals"] = [row["ordinal"] for row in inputs]
        with db.transaction():
            scope(db, key[0])
            if not still_leased(db, key, token) or not generation_state(db, key, config)["allowed"]:
                return {}
            db.execute("UPDATE source_imports SET generation=%s WHERE owner=%s AND source_id=%s",
                       (Jsonb(payload), *key))
        return payload

    result = run_extraction(passages, load_or_generate)
    if not result["verified"]:
        return result, "The model found no supported practice questions."
    return result, None


def save_extracted(db, key, result):
    message = None
    if result and result["raw"]:
        config = formatter_settings()
        # Older checkpoints were exclusively generated by xAI.
        provider = result["raw"].get("provider", "xai")
        if provider == config.provider and generation_state(db, key, config)["allowed"]:
            passages = {row["ordinal"]: row for row in result["passages"]}
            for proposal in result["verified"]:
                add_candidate(db, key, proposal, passages[proposal.ordinal], origin="grok" if provider == "xai" else provider,
                              model=result["raw"]["model"], pipeline=result["raw"]["pipeline"])
        else:
            message = "AI access changed. The source is still available."
    db.execute("UPDATE source_imports SET generation=NULL WHERE owner=%s AND source_id=%s", key)
    return message


def process_one(db):
    job = claim(db)
    if not job:
        return job is not None
    key = (job["owner"], job["source_id"])
    stage = job["stage"]
    failure = None
    message = None
    backoff = 0
    try:
        with db.transaction():
            scope(db, job["owner"])
            if not still_leased(db, key, job["token"]):
                return True
            if stage == "parse":
                data = db.execute("""SELECT s.kind,s.passage,i.location,i.blob,i.derive_title FROM sources s
                    JOIN source_imports i ON (s.owner,s.id)=(i.owner,i.source_id)
                    WHERE (s.owner,s.id)=(%s,%s)""", key).fetchone()
            elif stage == "embed":
                # Store each batch before yielding the job so retries only see unfinished passages.
                data = db.execute("""SELECT c.ordinal,c.passage,s.title FROM source_chunks c JOIN sources s
                    ON (s.owner,s.id)=(c.owner,c.source_id) WHERE c.owner=%s AND c.source_id=%s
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
            save, next_stage = save_embeddings, "extract" if generate and not job["reindex_only"] else "done"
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
        if stage == "embed" and job["attempts"] == MAX_ATTEMPTS and error.retry:
            # Finish independent extraction. Idle workers retry the missing vectors later.
            result, save = None, save_embeddings
            next_stage = "extract" if generate and not job["reindex_only"] else "done"
            backoff = 300 if next_stage == "done" else 0
            message = "Keyword search is ready. Semantic indexing will retry in the background."
        else:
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
            db.execute("""UPDATE import_jobs SET status=%s, message=%s, token=NULL,version=version+1,
                available_at=now()+make_interval(secs=>%s) WHERE owner=%s AND source_id=%s""",
                ("queued" if retry else "failed", str(failure), 2**job["attempts"], *key))
        else:
            message = save(db, key, result) or message
            if stage == "embed" and result is not None and next_stage != "embed":
                db.execute("UPDATE import_jobs SET indexed_version=%s WHERE owner=%s AND source_id=%s", (VERSION, *key))
            db.execute("""UPDATE import_jobs SET stage=%s,status=%s,attempts=0,token=NULL,
                available_at=now()+make_interval(secs=>%s),version=version+1,message=%s WHERE owner=%s AND source_id=%s""",
                (next_stage, "ready" if next_stage == "done" else "queued", backoff, message, *key))
    return True


def main():
    logging.basicConfig(level=logging.INFO)
    while True:
        try:
            with worker_connection() as db:
                while True:
                    if not process_one(db):
                        sleep(1)
        except psycopg.Error:
            logger.error("Import worker could not complete a database operation. Reconnecting.")
            sleep(3)


if __name__ == "__main__":
    main()
