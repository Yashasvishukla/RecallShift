from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fsrs import Card
from psycopg.types.json import Jsonb
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator

from .auth import DB, User
from .imports import no_nulls

router = APIRouter()
Kind = Literal["depends_on", "contrasts_with", "uses"]
Status = Literal["suggested", "approved", "dismissed"]
Explanation = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000),
    AfterValidator(no_nulls),
]
RELATION = {"depends_on": "depends on", "contrasts_with": "contrasts with", "uses": "uses"}
PAGE_SIZE = 20


class Tradeoffs(BaseModel, extra="forbid"):
    mechanism: Explanation
    workload: Explanation
    maintenance: Explanation


class Scenario(BaseModel, extra="forbid"):
    prompt: Explanation
    mechanism: Explanation
    rationale: Explanation
    reversal: Explanation


class Comparison(BaseModel, extra="forbid"):
    left: Tradeoffs
    right: Tradeoffs
    scenarios: tuple[Scenario, Scenario]


class Proposal(BaseModel, extra="forbid"):
    left_id: UUID
    right_id: UUID
    kind: Kind
    rationale: Explanation
    boundary: Explanation
    comparison: Comparison | None = None

    @model_validator(mode="after")
    def validate_shape(self):
        if self.left_id == self.right_id or (self.kind == "contrasts_with") != (self.comparison is not None):
            raise ValueError("Choose two concepts and complete the comparison for a contrast.")
        if self.comparison:
            first, second = self.comparison.scenarios
            if first.prompt.casefold().split() == second.prompt.casefold().split():
                raise ValueError("Write two different scenarios.")
        return self


class Decision(BaseModel, extra="forbid"):
    decision: Status
    version: int = Field(ge=1)


def evidence(db, owner, *ids):
    rows = db.execute("""SELECT i.id,i.prompt,i.source_id,i.source_version,i.chunk_ordinal AS ordinal,
        s.title,CASE WHEN s.kind='pdf' THEN p.page END AS page,i.reference AS quote,
        coalesce(p.start_offset,0) + strpos(coalesce(p.passage,s.passage),i.reference) - 1 AS quote_start
        FROM items i JOIN sources s ON (s.owner,s.id)=(i.owner,i.source_id)
        LEFT JOIN source_chunks p ON (p.owner,p.source_id,p.ordinal)=(i.owner,i.source_id,i.chunk_ordinal)
        WHERE i.owner=%s AND i.id=ANY(%s)""", (owner, list(ids))).fetchall()
    indexed = {row["id"]: row for row in rows}
    if any(item not in indexed for item in ids):
        raise HTTPException(404, "Choose two approved concepts from your library.")
    return [indexed[item] for item in ids]


@router.get("/concepts")
def concepts(user: User, db: DB, q: Annotated[str, StringConstraints(max_length=200), AfterValidator(no_nulls)] = "",
             offset: Annotated[int, Field(ge=0)] = 0):
    rows = db.execute("""SELECT i.id,i.prompt,i.source_id,s.title FROM items i
        JOIN sources s ON (s.owner,s.id)=(i.owner,i.source_id)
        WHERE i.owner=%s AND (strpos(lower(s.title),lower(%s))>0 OR strpos(lower(i.prompt),lower(%s))>0 OR %s='')
        ORDER BY lower(s.title),i.id LIMIT %s OFFSET %s""", (user, q, q, q, PAGE_SIZE + 1, offset)).fetchall()
    return {"items": rows[:PAGE_SIZE], "more": len(rows) > PAGE_SIZE}


@router.get("/concepts/{id}/related")
def related(id: UUID, kind: Kind, user: User, db: DB):
    left, = evidence(db, user, id)
    return db.execute("""SELECT i.id,i.prompt,i.source_id,s.title,m.terms
        FROM items i JOIN sources s ON (s.owner,s.id)=(i.owner,i.source_id)
        CROSS JOIN LATERAL (
            SELECT ARRAY(SELECT unnest(tsvector_to_array(to_tsvector('english', %s)))
                         INTERSECT
                         SELECT unnest(tsvector_to_array(to_tsvector('english', s.title || ' ' || i.reference)))
                         ORDER BY 1) AS terms
        ) m
        WHERE i.owner=%s AND i.source_id<>%s AND cardinality(m.terms)>=2
        AND NOT EXISTS (SELECT 1 FROM connections c WHERE c.owner=i.owner AND c.kind=%s
            AND ((c.left_id=%s AND c.right_id=i.id)
                 OR (c.kind='contrasts_with' AND c.right_id=%s AND c.left_id=i.id)))
        ORDER BY cardinality(m.terms) DESC,i.id LIMIT 5""",
        (left["title"] + " " + left["quote"], user, left["source_id"], kind, id, id)).fetchall()


@router.get("/connections")
def connections(user: User, db: DB, decision: Status = "suggested", concept: UUID | None = None,
                offset: Annotated[int, Field(ge=0)] = 0):
    if concept:
        evidence(db, user, concept)
    rows = db.execute("""SELECT c.id,c.kind,c.rationale,c.decision,l.title AS left_title,r.title AS right_title
        FROM connections c
        JOIN items a ON (a.owner,a.id)=(c.owner,c.left_id)
        JOIN items b ON (b.owner,b.id)=(c.owner,c.right_id)
        JOIN sources l ON (l.owner,l.id)=(a.owner,a.source_id)
        JOIN sources r ON (r.owner,r.id)=(b.owner,b.source_id)
        WHERE c.owner=%s AND c.decision=%s AND (%s::uuid IS NULL OR c.left_id=%s OR c.right_id=%s)
        ORDER BY c.created_at DESC,c.id LIMIT %s OFFSET %s""",
        (user, decision, concept, concept, concept, PAGE_SIZE + 1, offset)).fetchall()
    return {"items": rows[:PAGE_SIZE], "more": len(rows) > PAGE_SIZE}


@router.get("/connections/{id}")
def connection(id: UUID, user: User, db: DB):
    row = db.execute("SELECT * FROM connections WHERE owner=%s AND id=%s", (user, id)).fetchone()
    if row is None:
        raise HTTPException(404, "This connection could not be found.")
    row.pop("owner")
    row["left"], row["right"] = evidence(db, user, row.pop("left_id"), row.pop("right_id"))
    if row["comparison"]:
        row["comparison"].pop("scenarios")
    return row


@router.post("/connections", status_code=201)
def propose(data: Proposal, user: User, db: DB):
    left, right = evidence(db, user, data.left_id, data.right_id)
    if left["source_id"] == right["source_id"]:
        raise HTTPException(422, "Choose concepts from two different sources.")
    row = db.execute("""INSERT INTO connections(owner,left_id,right_id,kind,rationale,boundary,comparison)
        VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
        (user, data.left_id, data.right_id, data.kind, data.rationale, data.boundary,
         Jsonb(data.comparison.model_dump()) if data.comparison else None)).fetchone()
    if row is None:
        row = db.execute("""SELECT id FROM connections WHERE owner=%s AND kind=%s
            AND ((left_id=%s AND right_id=%s) OR (kind='contrasts_with' AND left_id=%s AND right_id=%s))""",
            (user, data.kind, data.left_id, data.right_id, data.right_id, data.left_id)).fetchone()
    return connection(row["id"], user, db)


@router.post("/connections/{id}/decision")
def decide(id: UUID, data: Decision, user: User, db: DB):
    # Serialize approval and withdrawal with session creation for the same learner.
    db.execute("SELECT id FROM learners WHERE id=%s FOR UPDATE", (user,))
    row = connection(id, user, db)
    if row["decision"] == data.decision and data.version in (row["version"], row["version"] - 1):
        return row
    if row["version"] != data.version or (row["decision"] == "dismissed" and data.decision == "approved"):
        raise HTTPException(409, "Reload the connection before changing its decision.")
    if data.decision == "approved":
        card = Card()
        relation = f'{row["left"]["title"]} {RELATION[row["kind"]]} {row["right"]["title"]}'
        db.execute("""INSERT INTO items(owner,id,connection_id,prompt,reference,state,due_at)
            VALUES (%s,gen_random_uuid(),%s,%s,%s,%s,%s) ON CONFLICT (owner,connection_id) DO NOTHING""",
            (user, id, f"Explain and qualify this relationship: {relation}.",
             f'{row["rationale"]}\n\nBoundary condition: {row["boundary"]}', Jsonb(card.to_dict()), card.due))
    db.execute("UPDATE connections SET decision=%s,version=version+1 WHERE owner=%s AND id=%s",
               (data.decision, user, id))
    return connection(id, user, db)
