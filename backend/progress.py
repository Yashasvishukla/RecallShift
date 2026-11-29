import asyncio
import json
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from .auth import COOKIE, DB, User, connect, digest
from .imports import check_import_capacity, job_status

router = APIRouter()
ACTIVE = {"queued", "running"}


def get_job(db, user, source_id):
    job = job_status(db, user, source_id)
    if not job:
        raise HTTPException(404, "This import could not be found.")
    return job


@router.get("/sources/{source_id}/status")
def status(source_id: UUID, user: User, db: DB):
    return get_job(db, user, source_id)


@router.post("/sources/{source_id}/status")
def change_status(source_id: UUID, action: Literal["retry", "cancel"], user: User, db: DB):
    if action == "retry":
        db.execute("SELECT 1 FROM learners WHERE id=%s FOR NO KEY UPDATE", (user,))
        if get_job(db, user, source_id)["status"] in {"failed", "cancelled"}:
            check_import_capacity(db, user)
            db.execute("""UPDATE import_jobs SET status='queued', attempts=0, message=NULL,
                available_at=now(),version=version+1 WHERE owner=%s AND source_id=%s
                AND status IN ('failed','cancelled')""", (user, source_id))
    else:
        cancelled = db.execute("""UPDATE import_jobs SET status='cancelled',token=NULL,message=NULL,version=version+1
            WHERE owner=%s AND source_id=%s AND status IN ('queued','running') RETURNING version""",
            (user, source_id)).fetchone()
        if cancelled:
            db.execute("UPDATE source_imports SET generation=NULL WHERE owner=%s AND source_id=%s", (user, source_id))
    return get_job(db, user, source_id)


def read_events(user, source_id, login, after):
    with connect() as db:
        session = db.execute("SELECT 1 FROM logins WHERE digest=%s AND owner=%s AND expires>now()",
                             (login, user)).fetchone()
        if not session:
            return None
        db.execute("SELECT set_config('app.owner',%s,true)", (str(user),))
        job = get_job(db, user, source_id)
        rows = db.execute("""SELECT source_id AS id,version,stage,status,message FROM import_events
            WHERE owner=%s AND source_id=%s AND version>%s ORDER BY version LIMIT 100""",
            (user, source_id, after)).fetchall()
        return rows, job


@router.get("/sources/{source_id}/events")
def events(source_id: UUID, request: Request, user: User, db: DB, expected_owner: UUID | None = None,
           last_event_id: Annotated[str | None, Header()] = None):
    if expected_owner is not None and expected_owner != user:
        raise HTTPException(401, "Your account changed. Sign in again.")
    get_job(db, user, source_id)
    login = digest(request.cookies.get(COOKIE, ""))

    async def stream():
        after = int(last_event_id) if last_event_id and last_event_id.isascii() and (
            last_event_id.isdecimal() and len(last_event_id) <= 9) else 0
        deadline = monotonic() + 25
        while monotonic() < deadline and not await request.is_disconnected():
            result = await run_in_threadpool(read_events, user, source_id, login, after)
            if result is None:
                return
            rows, job = result
            # Cross-statement reads can see a newer event than the status query.
            for row in rows:
                after = row["version"]
                yield f"id: {after}\ndata: {json.dumps(row, default=str)}\n\n"
            if job["status"] not in ACTIVE and after >= job["version"]:
                return
            yield ": heartbeat\n\n"
            await asyncio.sleep(2)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"X-Accel-Buffering": "no"})
