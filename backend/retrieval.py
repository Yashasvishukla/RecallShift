from typing import Annotated, Literal

from fastapi import APIRouter, Query

from .auth import DB, User
from .embeddings import VERSION, EmbeddingUnavailable, embed

router = APIRouter()
CANDIDATES = 100
EXACT_CHUNKS = 2000
SourceKind = Literal["note", "text", "url", "pdf"]


def lexical(db, owner, kind, query):
    return db.execute("""WITH search AS (SELECT websearch_to_tsquery('simple',%s) AS q),
        matches AS (
            SELECT s.id,s.title,s.kind,c.ordinal,c.page,c.passage,ts_rank_cd(c.lexical,q) AS score
            FROM source_chunks c JOIN sources s ON (c.owner,c.source_id)=(s.owner,s.id),search
            WHERE s.owner=%s AND s.kind LIKE %s AND c.lexical @@ q
            UNION ALL
            SELECT s.id,s.title,s.kind,c.ordinal,c.page,coalesce(c.passage,s.passage),2*ts_rank_cd(s.title_search,q)
            FROM sources s LEFT JOIN source_chunks c ON (c.owner,c.source_id,c.ordinal)=(s.owner,s.id,0),search
            WHERE s.owner=%s AND s.kind LIKE %s AND s.title_search @@ q
            UNION ALL
            SELECT s.id,s.title,s.kind,NULL,NULL,s.passage,ts_rank_cd(s.note_search,q)
            FROM sources s,search
            WHERE s.owner=%s AND s.kind='note' AND s.kind LIKE %s AND s.note_search @@ q
        ), best AS (
            SELECT DISTINCT ON (id) * FROM matches ORDER BY id,score DESC,ordinal
        )
        SELECT id,title,kind,ordinal,page,passage FROM best ORDER BY score DESC,id LIMIT %s""",
        (query, owner, kind, owner, kind, owner, kind, CANDIDATES)).fetchall()


def semantic(db, owner, kind, vector):
    passages = """SELECT s.id,s.title,s.kind,c.ordinal,c.page,c.passage,
            c.embedding <=> %s::vector AS distance
        FROM source_chunks c JOIN sources s ON (c.owner,c.source_id)=(s.owner,s.id)
        WHERE c.owner=%s AND s.kind LIKE %s AND c.embedding_version=%s AND c.embedding IS NOT NULL
    """
    args = (vector, owner, kind, VERSION)
    best = """SELECT id,title,kind,ordinal,page,passage FROM (
        SELECT DISTINCT ON (id) * FROM passages ORDER BY id,distance,ordinal
    ) sources ORDER BY distance,id LIMIT %s"""
    large = db.execute("""SELECT 1 FROM source_chunks WHERE owner=%s AND embedding IS NOT NULL
        AND embedding_version=%s LIMIT 1 OFFSET %s""", (owner, VERSION, EXACT_CHUNKS)).fetchone()
    if large:
        db.execute("SET LOCAL hnsw.iterative_scan = strict_order")
        db.execute("SET LOCAL hnsw.ef_search = 1000")
        rows = db.execute("WITH passages AS MATERIALIZED (" + passages + " ORDER BY distance LIMIT %s) " + best,
                          (*args, CANDIDATES * 4, CANDIDATES)).fetchall()
        if len(rows) == CANDIDATES:
            return rows
    # Exact source ranking also recovers selective tenant/type filters and long documents
    # that fill the approximate candidate window with several chunks of one source.
    return db.execute("WITH passages AS (" + passages + ") " + best, (*args, CANDIDATES)).fetchall()


@router.get("/search")
def search(user: User, db: DB, q: Annotated[str, Query(min_length=1, max_length=300)],
           kind: SourceKind | None = None, limit: Annotated[int, Query(ge=1, le=25)] = 10,
           cursor: Annotated[int, Query(ge=0, le=200)] = 0):
    query = q.strip()
    if not query:
        return {"items": [], "mode": "keyword", "next_cursor": None}
    scope = kind or "%"
    exact = lexical(db, user, scope, query)
    try:
        vectors = embed([query], query=True, timeout=1.5)
    except EmbeddingUnavailable:
        vectors = None
    neighbors = semantic(db, user, scope, vectors[0]) if vectors else []
    matches = {}
    scores = {}
    for ranked in (exact, neighbors):
        for position, row in enumerate(ranked, 1):
            key = row["id"]
            matches.setdefault(key, row)
            scores[key] = scores.get(key, 0) + 1 / (60 + position)
    ordered = sorted(matches, key=lambda key: -scores[key])
    result = []
    for key in ordered[cursor:cursor + limit]:
        row = matches[key]
        row["passage"] = row["passage"][:480]
        result.append(row)
    return {"items": result, "mode": "hybrid" if neighbors else "keyword",
            "next_cursor": cursor + limit if cursor + limit < len(ordered) else None}
