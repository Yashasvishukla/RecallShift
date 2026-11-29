import base64
import binascii
import hashlib
import json
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints, TypeAdapter, ValidationError

from .parsing import ImportFailure, web_address

PDF_BYTES = 5 * 1024 * 1024
BODY_BYTES = 4 * ((PDF_BYTES + 2) // 3) + 4096
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
Passage = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32000)]


class Note(BaseModel):
    id: UUID
    title: Title
    passage: Passage
    kind: Literal["note"] = "note"


class RemoteSource(BaseModel):
    id: UUID
    title: Title
    generate: bool = False


class TextImport(RemoteSource):
    kind: Literal["text"]
    passage: Passage


class URLImport(RemoteSource):
    kind: Literal["url"]
    url: str = Field(min_length=1, max_length=2048)


class PDFImport(RemoteSource):
    kind: Literal["pdf"]
    filename: Title
    content: str = Field(min_length=1, max_length=BODY_BYTES)


source_input = TypeAdapter(Note | TextImport | URLImport | PDFImport)


async def read_source(request: Request):
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > BODY_BYTES:
            raise HTTPException(413, "Choose a PDF of 5 MiB or smaller.")
        body.extend(chunk)
    try:
        return source_input.validate_json(body)
    except ValidationError:
        raise HTTPException(422, "Check the source fields and try again.") from None


def enqueue(data: RemoteSource, user, db):
    location = None
    blob = None
    passage = ""
    if isinstance(data, URLImport):
        try:
            location = web_address(data.url)
        except ImportFailure as error:
            raise HTTPException(422, str(error)) from None
    elif isinstance(data, PDFImport):
        location = data.filename
        try:
            blob = base64.b64decode(data.content, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(422, "Choose a valid PDF file.") from None
        if len(blob) > PDF_BYTES:
            raise HTTPException(413, "Choose a PDF of 5 MiB or smaller.")
        if not location.lower().endswith(".pdf") or not blob.startswith(b"%PDF-"):
            raise HTTPException(422, "Choose a valid PDF file.")
    else:
        passage = data.passage

    fingerprint = hashlib.sha256(json.dumps([
        data.kind, data.title, location, hashlib.sha256(blob).hexdigest() if blob else passage,
        data.generate,
    ], ensure_ascii=False).encode()).hexdigest()
    # Serialize capture receipts for this owner so concurrent duplicates resolve to one import.
    db.execute("SELECT id FROM learners WHERE id=%s FOR NO KEY UPDATE", (user,))
    prior = db.execute("""SELECT i.source_id,i.fingerprint FROM import_requests r
        JOIN source_imports i USING(owner,source_id) WHERE r.owner=%s AND r.key=%s""",
        (user, data.id)).fetchone()
    if prior:
        if prior["fingerprint"] != fingerprint:
            raise HTTPException(409, "This save was already used for different material.")
        return prior["source_id"]
    existing = db.execute("SELECT source_id FROM source_imports WHERE owner=%s AND fingerprint=%s",
                          (user, fingerprint)).fetchone()
    source_id = existing["source_id"] if existing else data.id
    if not existing:
        inserted = db.execute("""INSERT INTO sources(owner,id,title,passage,kind) VALUES (%s,%s,%s,%s,%s)
            ON CONFLICT DO NOTHING RETURNING id""", (user, source_id, data.title, passage, data.kind)).fetchone()
        if not inserted:
            raise HTTPException(409, "This save was already used for different material.")
        db.execute("""INSERT INTO source_imports(owner,source_id,fingerprint,location,blob,generate)
            VALUES (%s,%s,%s,%s,%s,%s)""", (user, source_id, fingerprint, location, blob, data.generate))
        db.execute("INSERT INTO import_jobs(owner,source_id) VALUES (%s,%s)", (user, source_id))
    db.execute("INSERT INTO import_requests VALUES (%s,%s,%s)", (user, data.id, source_id))
    return source_id


def job_status(db, owner, source_id):
    return db.execute("""SELECT source_id AS id, stage, status, version, message FROM import_jobs
        WHERE owner=%s AND source_id=%s""", (owner, source_id)).fetchone()
