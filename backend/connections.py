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
RELATION = {"depends_on": "depends on", "contrasts_with": "contrasts with", "uses": "uses",
            "related_to": "relates to", "shared_technology": "shares a technology with"}
PAGE_SIZE = 20
DISCOVERY_BATCH = 12


def add_connection_item(db, owner, id, kind, rationale, boundary, endpoints):
    card = Card()
    relation = f'{endpoints[0]["title"]} {RELATION[kind]} {endpoints[1]["title"]}'
    db.execute("""INSERT INTO items(owner,id,connection_id,prompt,reference,state,due_at)
        VALUES (%s,gen_random_uuid(),%s,%s,%s,%s,%s) ON CONFLICT (owner,connection_id) DO NOTHING""",
        (owner, id, f"Explain and qualify this relationship: {relation}.",
         f"{rationale}\n\nBoundary condition: {boundary}", Jsonb(card.to_dict()), card.due))


def cited_differences(db, owner, left, right):
    # A source can have many approved cards. Only facts actually quoted by these two cards qualify.
    return db.execute("""WITH choices AS (
        SELECT i.id,i.source_id,f.topic,f.facet,min(f.choice) AS choice FROM items i
        JOIN design_facts f ON (f.owner,f.source_id)=(i.owner,i.source_id)
            AND (i.chunk_ordinal IS NULL OR f.ordinal=i.chunk_ordinal)
        JOIN source_chunks c ON (c.owner,c.source_id,c.ordinal)=(f.owner,f.source_id,f.ordinal)
        WHERE i.owner=%s AND i.id IN (%s,%s) AND strpos(i.reference,
            substr(c.passage,f.quote_start-c.start_offset+1,f.quote_end-f.quote_start))>0
        GROUP BY i.id,i.source_id,f.topic,f.facet HAVING min(f.choice)=max(f.choice)
    ) SELECT a.topic,a.facet FROM choices a JOIN choices b USING(topic,facet)
        WHERE a.id=%s AND b.id=%s AND a.source_id<>b.source_id AND a.choice<>b.choice
        AND NOT EXISTS (SELECT 1 FROM design_facts f WHERE f.owner=%s
            AND (f.topic,f.facet)=(a.topic,a.facet)
            AND ((f.source_id=a.source_id AND f.choice<>a.choice)
              OR (f.source_id=b.source_id AND f.choice<>b.choice)))
        ORDER BY a.topic,a.facet""",
        (owner, left, right, left, right, owner)).fetchall()


def discover(db, owner, id):
    matches = db.execute("""WITH focus AS (
        SELECT id,source_id,reference,graph_technologies,graph_terms FROM items
        WHERE owner=%s AND id=%s AND source_id IS NOT NULL
    ), candidates AS (
        (SELECT i.id FROM focus f JOIN items i ON i.owner=%s
         WHERE i.source_id IS NOT NULL AND i.source_id<>f.source_id AND i.reference<>f.reference
         AND i.graph_technologies && f.graph_technologies
         ORDER BY i.id DESC LIMIT 80)
        UNION
        (SELECT i.id FROM focus f JOIN items i ON i.owner=%s
         WHERE i.source_id IS NOT NULL AND i.source_id<>f.source_id AND i.graph_terms<>f.graph_terms
         AND i.graph_terms && f.graph_terms
         ORDER BY i.id DESC LIMIT 160)
    ), signals AS (
        SELECT i.id,i.source_id,i.graph_terms,f.graph_terms AS focus_terms,
            ARRAY(SELECT unnest(i.graph_technologies) INTERSECT
                  SELECT unnest(f.graph_technologies) ORDER BY 1) AS technologies,
            ARRAY(SELECT unnest(i.graph_terms) INTERSECT
                  SELECT unnest(f.graph_terms) ORDER BY 1) AS terms
        FROM candidates c JOIN items i ON i.owner=%s AND i.id=c.id CROSS JOIN focus f
    ), ranked AS (
        SELECT DISTINCT ON (s.source_id) s.id,s.technologies,s.terms
        FROM signals s WHERE (cardinality(s.technologies)>0 OR
             (cardinality(s.terms)>=3 AND cardinality(s.terms)*2 >=
              least(cardinality(s.graph_terms),cardinality(s.focus_terms))))
        AND NOT EXISTS (
            SELECT 1 FROM connections c WHERE c.owner=%s
            AND c.kind IN ('shared_technology','related_to')
            AND ((c.left_id=%s AND c.right_id=s.id) OR (c.right_id=%s AND c.left_id=s.id))
        )
        ORDER BY s.source_id,cardinality(s.technologies) DESC,cardinality(s.terms) DESC,s.id
    )
    SELECT * FROM ranked ORDER BY cardinality(technologies) DESC,cardinality(terms) DESC,id LIMIT 3
    """, (owner, id, owner, owner, owner, owner, id, id)).fetchall()
    for match in matches:
        technologies = match["technologies"]
        differences = cited_differences(db, owner, id, match["id"]) if technologies else []
        if differences:
            kind, decision = "shared_technology", "approved"
            terms = sorted({row["topic"] for row in differences})
            dimensions = ", ".join(f'{row["topic"]} ({row["facet"]})' for row in differences)
            rationale = f"The passages describe different choices for {dimensions}."
            boundary = "Use the choices stated in each passage."
        else:
            kind, decision = "related_to", "suggested"
            terms = technologies or match["terms"][:8]
            rationale = "These passages mention " + ", ".join(terms) + "."
            boundary = "Check what the passages actually have in common."
        edge = db.execute("""INSERT INTO connections(owner,left_id,right_id,kind,rationale,boundary,
            decision,matched_terms) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT DO NOTHING RETURNING id""",
            (owner, match["id"], id, kind, rationale, boundary, decision, terms)).fetchone()
        if edge and differences:
            add_connection_item(db, owner, edge["id"], kind, rationale, boundary,
                                evidence(db, owner, match["id"], id))
    db.execute("UPDATE items SET graph_indexed=true WHERE owner=%s AND id=%s", (owner, id))


def add_concept(db, owner, id, source_id, prompt, reference, ordinal=None, source_version=1):
    # A per-learner lock lets concurrent approvals see one another during discovery.
    db.execute("SELECT id FROM learners WHERE id=%s FOR UPDATE", (owner,))
    card = Card()
    db.execute("""INSERT INTO items(owner,id,source_id,chunk_ordinal,source_version,prompt,reference,state,due_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
        (owner, id, source_id, ordinal, source_version, prompt, reference, Jsonb(card.to_dict()), card.due))
    discover(db, owner, id)


def discover_backlog(db, owner):
    pending = """SELECT id FROM items WHERE owner=%s AND source_id IS NOT NULL AND NOT graph_indexed
                 ORDER BY id LIMIT %s"""
    if not db.execute(pending, (owner, 1)).fetchone():
        return
    if db.execute("SELECT id FROM learners WHERE id=%s FOR UPDATE SKIP LOCKED", (owner,)).fetchone():
        for row in db.execute(pending, (owner, DISCOVERY_BATCH)).fetchall():
            discover(db, owner, row["id"])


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
    discover_backlog(db, user)
    rows = db.execute("""SELECT c.id,c.kind,c.rationale,c.decision,c.matched_terms,
        l.title AS left_title,r.title AS right_title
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
        add_connection_item(db, user, id, row["kind"], row["rationale"], row["boundary"],
                            (row["left"], row["right"]))
    elif row["decision"] == "approved":
        remove_from_session(db, user, id)
    db.execute("UPDATE connections SET decision=%s,version=version+1 WHERE owner=%s AND id=%s",
               (data.decision, user, id))
    return connection(id, user, db)


def remove_from_session(db, owner, connection_id):
    item = db.execute("SELECT id FROM items WHERE owner=%s AND connection_id=%s",
                      (owner, connection_id)).fetchone()
    row = db.execute("""SELECT id,queue,cursor FROM sessions WHERE owner=%s AND status<>'complete'
        FOR UPDATE""", (owner,)).fetchone()
    if not item or not row:
        return
    cursor, queue = row["cursor"], row["queue"]
    item_id = str(item["id"])
    remaining = queue[:cursor] + [entry for entry in queue[cursor:] if entry["id"] != item_id]
    if remaining == queue:
        return
    reset = queue[cursor]["id"] == item_id
    db.execute("""UPDATE sessions SET queue=%s,version=version+%s,
        answer=CASE WHEN %s THEN '' ELSE answer END,
        revealed_at=CASE WHEN %s THEN NULL ELSE revealed_at END,
        missed=NOT %s AND missed,status=CASE WHEN %s THEN 'complete' ELSE status END,
        saved_at=clock_timestamp() WHERE owner=%s AND id=%s""",
        (Jsonb(remaining), int(reset), reset, reset, reset, len(remaining) == cursor, owner, row["id"]))
