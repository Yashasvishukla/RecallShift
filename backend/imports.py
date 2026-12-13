import base64
import binascii
import hashlib
import json
from typing import Annotated, Literal
from urllib.parse import quote, urlsplit
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, TypeAdapter

from .auth import DB, User
from .embeddings import VERSION
from .parsing import ImportFailure, web_address
from .provider_settings import formatter_settings

router = APIRouter()
PDF_BYTES = 5 * 1024 * 1024
BODY_BYTES = 4 * ((PDF_BYTES + 2) // 3) + 4096

def no_nulls(value):
    if "\x00" in value:
        raise ValueError("Text contains an invalid character.")
    return value


Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180), AfterValidator(no_nulls)]
Passage = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32000), AfterValidator(no_nulls)]


class Note(BaseModel):
    id: UUID
    title: Title
    passage: Passage
    kind: Literal["note"] = "note"
    schedule_contexts: bool = False


class ImportSource(BaseModel):
    id: UUID
    title: Title
    generate: bool = False
    schedule_contexts: bool = False


class TextImport(ImportSource):
    kind: Literal["text"]
    passage: Passage


class URLImport(ImportSource):
    kind: Literal["url"]
    title: Title | None = None
    url: str = Field(min_length=1, max_length=2048)


class PDFImport(ImportSource):
    kind: Literal["pdf"]
    filename: Title
    content: str = Field(min_length=1, max_length=BODY_BYTES)


TypedSource = Annotated[Note | TextImport | URLImport | PDFImport, Field(discriminator="kind")]
source_input = TypeAdapter(TypedSource)
legacy_note = TypeAdapter(Note)


async def read_source(request: Request):
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > BODY_BYTES:
            raise HTTPException(413, "Choose a PDF of 5 MiB or smaller.")
        body.extend(chunk)
    try:
        data = json.loads(body)
        if not isinstance(data, dict):
            raise ValueError
        return (source_input if "kind" in data else legacy_note).validate_python(data)
    except ValueError:
        raise HTTPException(422, "Check the source fields and try again.") from None


def enqueue(data: ImportSource, user, db):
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
        data.generate, *([True] if data.schedule_contexts else []),
    ], ensure_ascii=False).encode()).hexdigest()
    # Serialize capture receipts for this owner so concurrent duplicates resolve to one import.
    config = formatter_settings()
    preferences = db.execute("""SELECT ai_processing AND brief_provider=%s AS ai_processing,ai_consent_version FROM learners
        WHERE id=%s FOR NO KEY UPDATE""", (config.provider, user)).fetchone()
    prior = db.execute("""SELECT i.source_id,i.fingerprint FROM import_requests r
        JOIN source_imports i USING(owner,source_id) WHERE r.owner=%s AND r.key=%s""",
        (user, data.id)).fetchone()
    if prior:
        if prior["fingerprint"] != fingerprint:
            raise HTTPException(409, "This save was already used for different material.")
        return prior["source_id"]
    consent_version = preferences["ai_consent_version"] if data.generate else 0
    existing = db.execute("""SELECT source_id FROM source_imports
        WHERE owner=%s AND fingerprint=%s AND consent_version=%s""",
        (user, fingerprint, consent_version)).fetchone()
    source_id = existing["source_id"] if existing else data.id
    if not existing:
        if data.generate and not preferences["ai_processing"]:
            raise HTTPException(422, f"Enable {config.name} in Settings before requesting suggestions.")
        derive_title = isinstance(data, URLImport) and data.title is None
        title = urlsplit(location).hostname[:180] if derive_title else data.title
        inserted = db.execute("""INSERT INTO sources(owner,id,title,passage,kind) VALUES (%s,%s,%s,%s,%s)
            ON CONFLICT DO NOTHING RETURNING id""", (user, source_id, title, passage, data.kind)).fetchone()
        if not inserted:
            raise HTTPException(409, "This save was already used for different material.")
        db.execute("""INSERT INTO source_imports(owner,source_id,fingerprint,location,blob,generate,
            consent_version,schedule_contexts,derive_title) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (user, source_id, fingerprint, location, blob, data.generate, consent_version, data.schedule_contexts, derive_title))
        db.execute("INSERT INTO import_jobs(owner,source_id) VALUES (%s,%s)", (user, source_id))
    db.execute("INSERT INTO import_requests VALUES (%s,%s,%s)", (user, data.id, source_id))
    return source_id


def job_status(db, owner, source_id):
    return db.execute("""SELECT j.source_id AS id,j.stage,j.status,j.version,j.message,
        coverage.passages,coverage.indexed_passages FROM import_jobs j CROSS JOIN LATERAL (
            SELECT count(*) AS passages,count(*) FILTER (
                WHERE embedding IS NOT NULL AND embedding_version=%s) AS indexed_passages
            FROM source_chunks c WHERE (c.owner,c.source_id)=(j.owner,j.source_id)
        ) coverage WHERE j.owner=%s AND j.source_id=%s""", (VERSION, owner, source_id)).fetchone()


@router.get("/sources/{source_id}/file")
def original_pdf(source_id: UUID, user: User, db: DB):
    original = db.execute("""SELECT i.location,i.blob FROM source_imports i
        JOIN sources s ON (s.owner,s.id)=(i.owner,i.source_id)
        WHERE i.owner=%s AND i.source_id=%s AND s.kind='pdf'""", (user, source_id)).fetchone()
    if not original:
        raise HTTPException(404, "This PDF could not be found.")
    filename = quote(original["location"], safe="")
    return Response(original["blob"], media_type="application/pdf", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
        "X-Content-Type-Options": "nosniff",
    })
