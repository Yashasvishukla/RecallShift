import hashlib
import json
from datetime import datetime, timezone
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fsrs import Card, Rating, Scheduler
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import candidates, connections, imports, operations, planning, progress, retrieval
from .auth import DB, User, router
from .candidates import Decision
from .imports import Note, PDFImport, TextImport, URLImport, enqueue, job_status, read_source

app = FastAPI(title="RecallShift", docs_url=None, redoc_url=None)
app.include_router(router)
app.include_router(progress.router)
app.include_router(retrieval.router)
app.include_router(candidates.router)
app.include_router(connections.router)
app.include_router(imports.router)
app.include_router(operations.router)
scheduler = Scheduler(enable_fuzzing=False)
ALGORITHM = "py-fsrs/6.3.0"


@app.exception_handler(RequestValidationError)
async def invalid_input(_request: Request, _error: RequestValidationError):
    return JSONResponse({"detail": "Check the fields and try again."}, status_code=422)


@app.middleware("http")
async def private_requests(request: Request, call_next):
    started = monotonic()
    status = 500
    try:
        # HTML forms cannot set this header. Cross-origin scripts have no CORS grant.
        if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("x-recallshift") != "1":
            response = JSONResponse({"detail": "Use the RecallShift workspace."}, status_code=403)
        else:
            response = await call_next(request)
        status = response.status_code
        response.headers["Cache-Control"] = "private, no-store"
        return response
    finally:
        route = getattr(request.scope.get("route"), "path", "unmatched")
        if route not in {"/health/live", "/health/ready"}:
            method = request.method if request.method in {"GET", "HEAD", "POST", "PUT",
                                                         "PATCH", "DELETE", "OPTIONS"} else "other"
            operations.emit(operations.request_logger, "api_response", route=route, method=method,
                            status=status, elapsed_ms=round((monotonic() - started) * 1000, 2))


def required(row):
    if row is None:
        raise HTTPException(404, "This record could not be found.")
    return row


def conflict(message="This session changed. Reload the saved session to continue."):
    raise HTTPException(409, message)


@app.post("/sources", status_code=201)
def capture(user: User, db: DB, response: Response,
            data: Annotated[Note | TextImport | URLImport | PDFImport, Depends(read_source)]):
    if not isinstance(data, Note):
        source_id = enqueue(data, user, db)
        status_url = f"/sources/{source_id}"
        response.status_code = 202
        response.headers["Location"] = status_url
        return {"id": source_id, "job_id": source_id, "status_url": status_url,
                "job": job_status(db, user, source_id)}
    db.execute("""INSERT INTO sources(owner,id,title,passage) VALUES (%s,%s,%s,%s)
        ON CONFLICT DO NOTHING""", (user, data.id, data.title, data.passage))
    row = source(data.id, user, db)
    if (row["title"], row["passage"], row["kind"]) != (data.title, data.passage, "note"):
        conflict("This save was already used for different material.")
    return row


@app.get("/sources")
def library(user: User, db: DB, offset: Annotated[int, Field(ge=0)] = 0):
    return db.execute("""SELECT s.id,s.title,s.kind,s.decision,s.created_at,j.status AS import_status
        FROM sources s LEFT JOIN import_jobs j ON (s.owner,s.id)=(j.owner,j.source_id)
        WHERE s.owner=%s ORDER BY s.created_at DESC,s.id LIMIT 50 OFFSET %s""", (user, offset)).fetchall()


@app.get("/sources/{id}")
def source(id: UUID, user: User, db: DB):
    row = required(db.execute("""SELECT s.id,s.title,CASE WHEN s.kind='note' THEN s.passage ELSE '' END AS passage,
        s.kind,s.decision,s.created_at,s.version,
        i.prompt,i.reference,i.due_at,m.location,m.final_url FROM sources s
        LEFT JOIN items i ON (s.owner,s.id)=(i.owner,i.id) AND i.chunk_ordinal IS NULL
        LEFT JOIN source_imports m ON (s.owner,s.id)=(m.owner,m.source_id)
        WHERE s.owner=%s AND s.id=%s""", (user, id)).fetchone())
    if row["kind"] != "note":
        row["job"] = job_status(db, user, id)
        row["candidates"] = candidates.candidate_list(db, (user, id))
        row["chunks"] = db.execute("""SELECT ordinal,page,start_offset,end_offset,passage FROM source_chunks
            WHERE owner=%s AND source_id=%s ORDER BY ordinal""", (user, id)).fetchall()
    return row


@app.post("/sources/{id}/decisions")
def decide(id: UUID, data: Decision, user: User, db: DB):
    if data.candidate_id:
        return candidates.decide_candidate(db, (user, id), data)
    if data.reference is not None:
        data.reference = data.reference.strip()
    row = required(db.execute("SELECT * FROM sources WHERE owner=%s AND id=%s FOR UPDATE",
                              (user, id)).fetchone())
    if row["kind"] != "note":
        raise HTTPException(422, "Choose an individual candidate to review.")
    if row["decision"] != "pending":
        existing = source(id, user, db)
        if (data.version == row["version"] - 1 and (existing["decision"], existing["prompt"],
            existing["reference"]) == (data.decision, data.prompt, data.reference)):
            return existing
        conflict("This note already has a decision. Reload to see it.")
    if row["version"] != data.version:
        conflict("The note has changed. Reload to review it.")
    if data.decision == "approved":
        if not data.prompt or not data.reference or data.reference not in row["passage"]:
            raise HTTPException(422, "Enter a question and quote its answer from the passage.")
        card = Card()
        db.execute("""INSERT INTO items(owner,id,source_id,prompt,reference,state,due_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (user, id, id, data.prompt, data.reference, Jsonb(card.to_dict()), card.due))
    db.execute("UPDATE sources SET decision=%s,version=version+1 WHERE owner=%s AND id=%s",
               (data.decision, user, id))
    return source(id, user, db)


@app.get("/revision/plan")
def plan(user: User, db: DB):
    budget = db.execute("SELECT budget FROM learners WHERE id=%s", (user,)).fetchone()["budget"]
    policy, displaced, items = planning.plan_queue(db, user, budget)
    session = db.execute("""SELECT id,status,cursor,jsonb_array_length(queue) AS total FROM sessions
        WHERE owner=%s ORDER BY (status<>'complete') DESC,saved_at DESC LIMIT 1""", (user,)).fetchone()
    return {**planning.summary(db, user), "budget": budget, "items": items, "session": session,
            "policy": policy, "displaced_due": displaced}


class Start(BaseModel):
    key: UUID


@app.post("/sessions")
def start(data: Start, user: User, db: DB):
    budget = db.execute("SELECT budget FROM learners WHERE id=%s FOR UPDATE", (user,)).fetchone()["budget"]
    prior = db.execute("SELECT session_id AS id FROM session_starts WHERE owner=%s AND key=%s",
                       (user, data.key)).fetchone()
    if prior:
        return prior
    active = db.execute("SELECT id FROM sessions WHERE owner=%s AND status<>'complete'", (user,)).fetchone()
    if not active:
        policy, displaced, items = planning.plan_queue(db, user, budget)
        queue = [{**{k: row[k] for k in ("revision", "mode", "scenario", "reason")},
                  "id": str(row["id"])} for row in items]
        if not queue:
            conflict("No questions are due.")
        active = db.execute("""INSERT INTO sessions(owner,queue,plan_policy,plan_budget,displaced_due)
            VALUES (%s,%s,%s,%s,%s) RETURNING id""", (user, Jsonb(queue), policy, budget, displaced)).fetchone()
    db.execute("INSERT INTO session_starts VALUES (%s,%s,%s)", (user, data.key, active["id"]))
    return active


def load_session(user, id, db, lock=False):
    sql = "SELECT * FROM sessions WHERE owner=%s AND id=%s"
    return required(db.execute(sql + (" FOR UPDATE" if lock else ""), (user, id)).fetchone())


def practice_content(item, queue_entry, comparison):
    if queue_entry.get("mode") != "apply":
        return item["prompt"], item["reference"]
    scenario = comparison["scenarios"][queue_entry["scenario"]]
    reference = "\n".join(f"{label}: {scenario[key]}" for label, key in (
        ("Mechanism", "mechanism"), ("Workload rationale", "rationale"), ("Reversal condition", "reversal")))
    return scenario["prompt"], reference


@app.get("/sessions/{id}")
def session(id: UUID, user: User, db: DB):
    row = load_session(user, id, db)
    result = {k: row[k] for k in ("id", "status", "cursor", "version", "answer", "missed", "saved_at")}
    result.update(total=len(row["queue"]), question=None, revealed=bool(row["revealed_at"]))
    if row["status"] != "complete":
        item = row["queue"][row["cursor"]]
        question = db.execute("""SELECT i.id,i.prompt,i.reference,i.connection_id,s.title,
            c.left_id,c.right_id,c.comparison,
            CASE WHEN v.revealed THEN coalesce(p.passage,s.passage) END AS passage,
            CASE WHEN v.revealed THEN i.source_id END AS source_id,
            CASE WHEN v.revealed THEN p.ordinal END AS ordinal,
            CASE WHEN v.revealed AND s.kind='pdf' THEN p.page END AS page
            FROM items i LEFT JOIN sources s ON (i.owner,i.source_id)=(s.owner,s.id)
            LEFT JOIN source_chunks p ON (p.owner,p.source_id,p.ordinal)=(i.owner,i.source_id,i.chunk_ordinal)
            LEFT JOIN connections c ON (c.owner,c.id)=(i.owner,i.connection_id)
            CROSS JOIN (SELECT %s::boolean AS revealed) v WHERE i.owner=%s AND i.id=%s""",
            (result["revealed"], user, item["id"])).fetchone()
        prompt, reference = practice_content(question, item, question.pop("comparison"))
        left_id, right_id = question.pop("left_id"), question.pop("right_id")
        evidence = []
        if question.pop("connection_id"):
            endpoints = connections.evidence(db, user, left_id, right_id)
            question["title"] = " / ".join(e["title"] for e in endpoints)
            if result["revealed"]:
                evidence = endpoints
        question.update(prompt=prompt, reference=reference if result["revealed"] else None,
                        revision=item["revision"], prompt_version=1, mode=item.get("mode", "recall"),
                        reason=item.get("reason"), evidence=evidence)
        result["question"] = question
    return result


class Change(BaseModel):
    version: int
    cursor: int


class Draft(Change):
    action: Literal["save", "reveal", "miss", "pause", "resume"]
    answer: str = Field(default="", max_length=12000)


@app.patch("/sessions/{id}/draft")
def draft(id: UUID, data: Draft, user: User, db: DB):
    row = load_session(user, id, db, True)
    if (row["status"] == "complete" or data.cursor != row["cursor"] or data.version != row["version"]
        or (row["status"] == "paused") != (data.action == "resume")):
        conflict()
    revealed = row["revealed_at"]
    answer = data.answer
    missed = row["missed"]
    if revealed or data.action == "resume":
        if data.action not in ("pause", "resume"):
            conflict()
        answer = row["answer"]
    if data.action in ("reveal", "miss"):
        missed = data.action == "miss"
        if not missed and not answer.strip():
            raise HTTPException(422, "Write an answer or choose Couldn’t recall.")
        revealed = datetime.now(timezone.utc)
    status = "paused" if data.action == "pause" else "active"
    db.execute("""UPDATE sessions SET answer=%s,missed=%s,revealed_at=%s,status=%s,
        version=version+1,saved_at=clock_timestamp() WHERE owner=%s AND id=%s""",
        (answer, missed, revealed, status, user, id))
    return session(id, user, db)


class Review(Change):
    key: UUID
    item_id: UUID
    revision: int
    prompt_version: Literal[1]
    rating: Literal["Again", "Hard", "Good", "Easy"]


@app.post("/sessions/{id}/attempts")
def rate(id: UUID, data: Review, user: User, db: DB):
    row = load_session(user, id, db, True)
    checksum = hashlib.sha256(json.dumps([str(id), data.model_dump(mode="json")],
                                          sort_keys=True).encode()).hexdigest()
    receipt = db.execute("SELECT key,due_at,payload_hash FROM attempts WHERE owner=%s AND key=%s",
                         (user, data.key)).fetchone()
    if receipt:
        if receipt.pop("payload_hash") != checksum:
            conflict("This review key was already used for a different rating.")
        return receipt
    if (row["status"] != "active" or not row["revealed_at"] or row["cursor"] != data.cursor
        or row["version"] != data.version
        or (row["queue"][data.cursor]["id"], row["queue"][data.cursor]["revision"])
        != (str(data.item_id), data.revision)):
        conflict()
    if row["missed"] and data.rating != "Again":
        raise HTTPException(422, "Choose Again after a missed recall.")
    item = required(db.execute("SELECT * FROM items WHERE owner=%s AND id=%s FOR UPDATE",
                               (user, data.item_id)).fetchone())
    if item["revision"] != data.revision:
        conflict()
    queue_entry = row["queue"][data.cursor]
    comparison = None
    if queue_entry.get("mode") == "apply":
        comparison = db.execute("SELECT comparison FROM connections WHERE owner=%s AND id=%s",
                                (user, item["connection_id"])).fetchone()["comparison"]
    prompt, reference = practice_content(item, queue_entry, comparison)
    reviewed = datetime.now(timezone.utc)
    after, _ = scheduler.review_card(Card.from_dict(item["state"]), Rating[data.rating], reviewed)
    receipt = db.execute("""INSERT INTO attempts(owner,key,payload_hash,session_id,position,item_id,
        prompt_version,rubric_version,source_version,prompt,reference,answer,missed,revealed_at,
        reviewed_at,rating,algorithm,parameters,prior_state,next_state,due_at,practice_mode,scenario_index)
        VALUES (%s,%s,%s,%s,%s,%s,1,1,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING key,due_at""",
        (user, data.key, checksum, id, data.cursor, item["id"], item["source_version"], prompt, reference,
         row["answer"], row["missed"], row["revealed_at"], reviewed, data.rating, ALGORITHM,
         Jsonb(scheduler.to_dict()), Jsonb(item["state"]), Jsonb(after.to_dict()), after.due,
         queue_entry.get("mode", "recall"), queue_entry.get("scenario"))).fetchone()
    db.execute("UPDATE items SET state=%s,revision=revision+1,due_at=%s WHERE owner=%s AND id=%s",
               (Jsonb(after.to_dict()), after.due, user, item["id"]))
    db.execute("""UPDATE sessions SET cursor=cursor+1,version=version+1,answer='',missed=false,
        revealed_at=NULL,saved_at=clock_timestamp(),
        status=CASE WHEN cursor+1=jsonb_array_length(queue) THEN 'complete' ELSE 'active' END
        WHERE owner=%s AND id=%s""", (user, id))
    return receipt


@app.get("/history")
def history(user: User, db: DB, session_id: UUID | None = None, offset: Annotated[int, Field(ge=0)] = 0):
    if session_id:
        load_session(user, session_id, db)
    return db.execute("""SELECT a.key,a.session_id,a.item_id,a.prompt,a.reference,a.answer,a.missed,a.rating,a.origin,
        a.revealed_at,a.reviewed_at,a.due_at,a.prompt_version,a.rubric_version,a.source_version,a.algorithm,
        i.source_id,i.chunk_ordinal,i.connection_id,a.practice_mode,a.scenario_index
        FROM attempts a JOIN items i ON (a.owner,a.item_id)=(i.owner,i.id)
        WHERE a.owner=%s AND (%s::uuid IS NULL OR a.session_id=%s)
        ORDER BY a.reviewed_at DESC,a.key LIMIT 100 OFFSET %s""",
        (user, session_id, session_id, offset)).fetchall()
