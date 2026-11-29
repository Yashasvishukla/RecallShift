from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from fsrs import Card
from psycopg.types.json import Jsonb
from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from .auth import DB, User
from .imports import no_nulls

router = APIRouter()
Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
                   AfterValidator(no_nulls)]
Quote = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1800),
                  AfterValidator(no_nulls)]
CandidateFields = """id,ordinal,source_version,origin,model,pipeline,prompt,reference,
                     quote_start,quote_end,decision,version"""


class Proposal(BaseModel, extra="forbid"):
    ordinal: int = Field(ge=0)
    prompt: Prompt
    quote: Quote


class ManualCandidate(Proposal):
    id: UUID


class Decision(BaseModel):
    candidate_id: UUID | None = None
    version: int = Field(ge=1)
    decision: Literal["approved", "rejected"]
    prompt: Prompt | None = None
    reference: str | None = Field(default=None, min_length=1, max_length=32000)


def anchor(chunk, quote):
    offset = chunk["passage"].find(quote)
    if offset < 0:
        return None
    start = chunk["start_offset"] + offset
    return start, start + len(quote)


def add_candidate(db, key, proposal, chunk, *, origin, model=None, pipeline=None, candidate_id=None):
    span = anchor(chunk, proposal.quote)
    if not span:
        raise HTTPException(422, "Quote the answer exactly as it appears in the selected passage.")
    return db.execute(f"""INSERT INTO source_candidates(
        owner,source_id,id,ordinal,source_version,origin,model,pipeline,proposed_prompt,proposed_reference,
        prompt,reference,quote_start,quote_end)
        VALUES (%s,%s,coalesce(%s,gen_random_uuid()),%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT DO NOTHING RETURNING {CandidateFields}""",
        (*key, candidate_id, proposal.ordinal, chunk["source_version"], origin, model, pipeline,
         proposal.prompt, proposal.quote, proposal.prompt, proposal.quote, *span)).fetchone()


def candidate_list(db, key):
    return db.execute(f"""SELECT {CandidateFields} FROM source_candidates
        WHERE owner=%s AND source_id=%s ORDER BY ordinal,id""", key).fetchall()


@router.post("/sources/{source_id}/candidates", status_code=201)
def author(source_id: UUID, data: ManualCandidate, user: User, db: DB):
    key = (user, source_id)
    chunk = db.execute("""SELECT c.passage,c.start_offset,s.version AS source_version FROM source_chunks c
        JOIN sources s ON (c.owner,c.source_id)=(s.owner,s.id)
        WHERE c.owner=%s AND c.source_id=%s AND c.ordinal=%s""", (*key, data.ordinal)).fetchone()
    if not chunk:
        raise HTTPException(404, "This passage could not be found.")
    candidate = add_candidate(db, key, data, chunk, origin="manual", candidate_id=data.id)
    if candidate:
        return candidate
    prior = db.execute(f"""SELECT {CandidateFields},proposed_prompt,proposed_reference FROM source_candidates
        WHERE owner=%s AND source_id=%s AND id=%s""", (*key, data.id)).fetchone()
    if (prior["ordinal"], prior["origin"], prior.pop("proposed_prompt"), prior.pop("proposed_reference")) != (
            data.ordinal, "manual", data.prompt, data.quote):
        raise HTTPException(409, "This save was already used for a different question.")
    return prior


def decide_candidate(db, key, data: Decision):
    row = db.execute(f"""SELECT {CandidateFields},proposed_prompt,proposed_reference FROM source_candidates
        WHERE owner=%s AND source_id=%s AND id=%s FOR UPDATE""", (*key, data.candidate_id)).fetchone()
    if not row:
        raise HTTPException(404, "This candidate could not be found.")
    proposed_prompt = row.pop("proposed_prompt")
    proposed_reference = row.pop("proposed_reference")
    prompt = data.prompt or proposed_prompt
    reference = data.reference.strip() if data.reference is not None else proposed_reference
    if row["decision"] != "pending":
        if (data.version == row["version"] - 1 and data.decision == row["decision"]
                and (data.decision == "rejected" or (prompt, reference) == (row["prompt"], row["reference"]))):
            return row
    if row["decision"] != "pending" or row["version"] != data.version:
        return JSONResponse(
            jsonable_encoder({"detail": "This question changed. Reload to review it.", "candidate": row}),
            status_code=409,
        )
    span = (row["quote_start"], row["quote_end"])
    if data.decision == "approved":
        chunk = db.execute("""SELECT passage,start_offset FROM source_chunks
            WHERE owner=%s AND source_id=%s AND ordinal=%s""", (*key, row["ordinal"])).fetchone()
        span = anchor(chunk, reference) if reference else None
        if not span:
            raise HTTPException(422, "Quote the answer exactly as it appears in the selected passage.")
        card = Card()
        db.execute("""INSERT INTO items(owner,id,source_id,chunk_ordinal,source_version,prompt,reference,state,due_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (key[0], row["id"], key[1], row["ordinal"], row["source_version"], prompt, reference,
             Jsonb(card.to_dict()), card.due))
    else:
        prompt, reference = row["prompt"], row["reference"]
    return db.execute(f"""UPDATE source_candidates SET decision=%s,version=version+1,
        prompt=%s,reference=%s,quote_start=%s,quote_end=%s
        WHERE owner=%s AND source_id=%s AND id=%s RETURNING {CandidateFields}""",
        (data.decision, prompt, reference, *span, *key, row["id"])).fetchone()
