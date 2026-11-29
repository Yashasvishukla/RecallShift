import logging
import os
from time import sleep
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from .parsing import ImportFailure, chunks, fetch_page, pdf_pages

MAX_ATTEMPTS = 3
LEASE_SECONDS = 180
logger = logging.getLogger(__name__)


def worker_connection():
    return psycopg.connect(os.environ["WORKER_DATABASE_URL"], autocommit=True, row_factory=dict_row,
                           options="-c timezone=UTC")


def scope(db, owner):
    db.execute("SELECT set_config('app.owner',%s,true)", (str(owner),))


def claim(db):
    with db.transaction():
        job = db.execute("""SELECT owner,source_id,stage,attempts FROM import_jobs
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


def process_one(db):
    job = claim(db)
    if not job:
        return job is not None
    key = (job["owner"], job["source_id"])
    with db.transaction():
        scope(db, job["owner"])
        data = db.execute("""SELECT s.kind,s.passage,i.location,i.blob FROM sources s
            JOIN source_imports i ON (s.owner,s.id)=(i.owner,i.source_id)
            WHERE (s.owner,s.id)=(%s,%s)""", key).fetchone()
    try:
        parsed = parse_source(data)
        failure = None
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
            db.execute("""UPDATE import_jobs SET status=%s, message=%s, token=NULL,version=version+1,
                available_at=now()+make_interval(secs=>%s) WHERE owner=%s AND source_id=%s""",
                ("queued" if retry else "failed", str(failure), 2**job["attempts"], *key))
        else:
            save_parsed(db, key, parsed)
            db.execute("""UPDATE import_jobs SET stage='done',status='ready',attempts=0,token=NULL,
                available_at=now(),version=version+1 WHERE owner=%s AND source_id=%s""", key)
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
