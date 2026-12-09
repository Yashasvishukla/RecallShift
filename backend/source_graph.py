import os
import re
from collections import Counter
from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb

from .auth import DB, User
from .embeddings import VERSION
from .reading import COMMON, SENTENCE

router = APIRouter()
MAX_NEIGHBORS = 6
SAMPLES = 8
CANDIDATES = 40
NEIGHBOR_DEPTH = 24
WORD = re.compile(r"[^\W_][\w-]*", re.UNICODE)
GENERIC = COMMON | set(
    "across application applications article basic based build chapter code component content "
    "context data designed different documentation example feature framework general getting guide information "
    "input install introduction library model output overview pattern process product project "
    "protocol result section server service software standard start system technology tool using version".split()
)
PHRASE_BOUNDARY = COMMON | set("a an as at be by do go he if in is it me my no of on or so to up us we".split())
CONDITION = re.compile(r"^if\b|\b(?:only if|only when|must|cannot|unless|requires?)\b", re.I)
APPLICATION = re.compile(r"\b(?:used (?:to|for|in)|for example|applied (?:to|in)|use case)\b", re.I)
MECHANISM = re.compile(r"\b(?:works by|operates by|is implemented by|achieves [^.;]+ by)\b", re.I)
DEFINITION = re.compile(r"^\s+(?:(?:is|are) (?:a|an|the|defined as)|means|refers to|stands for)\b", re.I)
QUOTE_LIMIT = 360


def normalize(word):
    word = word.casefold()
    if len(word) > 5 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


class Signals:
    def __init__(self, text):
        self.names = {normalize(word): word for word in WORD.findall(text)
                      if len(word) >= 2 and not word.isdecimal()}
        self.important = {normalize(word) for word in self.names.values()
                          if normalize(word) not in GENERIC and (len(word) >= 5 or word.isupper())}
        self.phrases = {}
        for sentence in SENTENCE.split(text):
            words = WORD.findall(sentence)
            for size in (2, 3, 4):
                for index in range(len(words) - size + 1):
                    phrase = words[index:index + size]
                    key = tuple(map(normalize, phrase))
                    if key[0] in PHRASE_BOUNDARY or key[-1] in PHRASE_BOUNDARY or len(set(key)) < 2:
                        continue
                    if len(set(key) & self.important) or size >= 3:
                        self.phrases.setdefault(key, " ".join(phrase))

    def contains(self, term):
        return term[0] in self.names if len(term) == 1 else term in self.phrases

    def mention(self, term):
        return self.names[term[0]] if len(term) == 1 else self.phrases[term]


def vector_neighbors(db, owner, source_id):
    db.execute("SET LOCAL hnsw.iterative_scan = strict_order")
    return db.execute("""WITH numbered AS (
        SELECT ordinal,embedding,ntile(%s) OVER (ORDER BY ordinal) AS band
        FROM source_chunks WHERE owner=%s AND source_id=%s AND embedding IS NOT NULL AND embedding_version=%s
    ), samples AS (
        SELECT DISTINCT ON (band) ordinal,embedding FROM numbered ORDER BY band,ordinal
    ), neighbors AS (
        SELECT s.ordinal AS focal,n.*
        FROM samples s CROSS JOIN LATERAL (
            SELECT c.source_id,c.ordinal,c.embedding <=> s.embedding AS distance
            FROM source_chunks c WHERE c.owner=%s AND c.source_id<>%s
                AND c.embedding IS NOT NULL AND c.embedding_version=%s
            ORDER BY distance LIMIT %s
        ) n WHERE n.distance<=0.28
    ), best AS (
        SELECT DISTINCT ON (source_id) * FROM neighbors ORDER BY source_id,distance,focal,ordinal
    )
    SELECT source_id,focal,ordinal,1-distance AS score FROM best ORDER BY distance,source_id LIMIT %s""",
        (SAMPLES, owner, source_id, VERSION, owner, source_id, VERSION, NEIGHBOR_DEPTH, CANDIDATES)).fetchall()


def candidate_passages(db, owner, source, query, vector, focus_ordinals):
    ids = [row["source_id"] for row in vector]
    pairs = {row["source_id"]: row["ordinal"] for row in vector}
    return db.execute("""WITH terms AS (SELECT to_tsquery('english',%s) AS q),
    lexical AS (
        SELECT c.source_id,max(ts_rank_cd(to_tsvector('english',c.passage),q)) AS score
        FROM source_chunks c,terms WHERE c.owner=%s AND c.source_id<>%s AND to_tsvector('english',c.passage) @@ q
        GROUP BY c.source_id ORDER BY score DESC,c.source_id LIMIT %s
    ), candidates AS (
        SELECT source_id FROM lexical UNION SELECT unnest(%s::uuid[])
    ), matches AS (
        SELECT c.source_id,s.title,s.kind,c.ordinal,c.passage,c.embedding,c.embedding_version,row_number() OVER (
            PARTITION BY c.source_id ORDER BY
                (c.ordinal=(%s::jsonb->>c.source_id::text)::integer) DESC NULLS LAST,
                ts_rank_cd(to_tsvector('english',c.passage),q) DESC,c.ordinal
        ) AS rank
        FROM candidates m JOIN source_chunks c ON c.owner=%s AND c.source_id=m.source_id
        JOIN sources s ON (s.owner,s.id)=(c.owner,c.source_id) CROSS JOIN terms
    )
    SELECT m.source_id,m.title,m.kind,m.ordinal,m.passage,coalesce(scores.by_focal,'{}'::jsonb) AS similarities
    FROM matches m LEFT JOIN LATERAL (
        SELECT jsonb_object_agg(f.ordinal,1-(f.embedding <=> m.embedding)) AS by_focal
        FROM source_chunks f WHERE f.owner=%s AND f.source_id=%s AND f.ordinal=ANY(%s::int[])
          AND f.embedding_version=%s AND f.embedding IS NOT NULL
    ) scores ON m.embedding_version=%s AND m.embedding IS NOT NULL
    WHERE m.rank<=%s ORDER BY m.source_id,m.rank""",
        (query, owner, source, CANDIDATES, ids, Jsonb({str(id): n for id, n in pairs.items()}),
         owner, owner, source, focus_ordinals, VERSION, VERSION, SAMPLES)).fetchall()


def segment(rows):
    return [(row, Signals(row["passage"])) for row in rows]


def topic_span(text, term):
    words = list(WORD.finditer(text))
    size = len(term)
    for start in range(len(words) - size + 1):
        matches = words[start:start + size]
        if tuple(normalize(match[0]) for match in matches) == term:
            return matches[0].start(), matches[-1].end()
    return None


def evidence_aspect(text, end):
    if DEFINITION.match(text[end:]):
        return "Definition"
    if CONDITION.search(text):
        return "Condition"
    if APPLICATION.search(text):
        return "Application"
    if MECHANISM.search(text):
        return "Mechanism"
    return None


def evidence_excerpt(row, term):
    text = row["passage"]
    options = []
    for fragment in SENTENCE.split(text):
        line = fragment.strip()
        span = topic_span(line, term)
        if not span:
            continue
        start, end = span
        aspect = evidence_aspect(line, end)
        score = (len(line) <= QUOTE_LIMIT, min(12, len(Signals(line).important)) + 4 * bool(aspect))
        options.append((score, line, start, end, aspect))
    if not options:
        return None
    _, line, start, end, aspect = max(options, key=lambda option: option[0])
    # Keep one continuous excerpt and retain the shared topic when cropping a long sentence.
    limit = max(QUOTE_LIMIT, end - start)
    left = min(max(0, start - limit // 3), max(0, len(line) - limit))
    right = max(end, min(len(line), left + limit))
    left = max(0, right - limit)
    left_boundary = line.find(" ", left, start) if left else -1
    right_boundary = line.rfind(" ", end, right) if right < len(line) else -1
    if left_boundary >= 0:
        left = left_boundary + 1
    if right_boundary >= 0:
        right = right_boundary
    return {
        "ordinal": row["ordinal"], "quote": line[left:right],
        "before": line[left:start], "match": line[start:end], "after": line[end:right],
        "leading_cut": left > 0, "trailing_cut": right < len(line),
        "aspect": aspect if left == 0 and right == len(line) else None,
        "context": text,
    }


def verify_relation(left_title, right_title, left, right, frequencies, library_size):
    common_title_terms = left_title.important & right_title.important
    common_title_phrases = left_title.phrases.keys() & right_title.phrases.keys()
    left_counts = Counter(term for _, signals in left for term in signals.phrases)
    right_counts = Counter(term for _, signals in right for term in signals.phrases)
    options = []
    for a, left_signals in left:
        for b, right_signals in right:
            similarity = b.get("similarities", {}).get(str(a["ordinal"]))
            cosine = similarity or 0
            shared = left_signals.important & right_signals.important
            distinctive = {word for word in shared if frequencies[word] <= max(2, library_size // 3)}
            distinctive.update(shared & common_title_terms)
            if not distinctive and not common_title_phrases:
                continue
            for term in (left_signals.phrases.keys() & right_signals.phrases.keys()) | {(word,) for word in distinctive}:
                title_support = int(left_title.contains(term)) + int(right_title.contains(term))
                content_support = len(set(term) & distinctive)
                other_context = len(distinctive - set(term))
                independent = left_counts[term] > 1 and right_counts[term] > 1
                if len(term) >= 2:
                    # Boilerplate can occur in many passages. A term outside both titles needs
                    # corroboration from repeated content, surrounding terms and the vectors.
                    accepted = title_support == 2 or bool(content_support and (
                        (title_support == 1 and other_context and (cosine >= 0.80 or set(term) & common_title_terms))
                        or (independent and other_context >= 2 and cosine >= 0.83)
                    ))
                else:
                    # A title word can be a homonym. A vector score cannot clear this rule by itself.
                    accepted = title_support == 2 and bool(other_context)
                if accepted:
                    score = 4 * title_support + 2 * content_support + len(term) + min(other_context, 4)
                    score += int(independent) + 2 * cosine
                    options.append((score, term, a, b, similarity))
    for score, term, a, b, similarity in sorted(options, key=lambda option: (option[0], option[1]), reverse=True):
        focus_excerpt = evidence_excerpt(a, term)
        related_excerpt = evidence_excerpt(b, term)
        if not focus_excerpt or not related_excerpt:
            continue
        if len(term) == 1:
            focus_context = Signals(focus_excerpt["quote"]).important
            related_context = Signals(related_excerpt["quote"]).important
            if not (focus_context & related_context) - set(term):
                continue
        names = [focus_excerpt["match"], related_excerpt["match"]]
        names.extend(title.mention(term) for title in (left_title, right_title) if title.contains(term))
        return {
            "topic": min(names, key=lambda name: (len(name), name.casefold(), name)), "rank": score,
            "similarity": round(similarity, 3) if similarity is not None else None,
            "evidence": {"focus": focus_excerpt, "related": related_excerpt},
        }
    return None


@router.get("/sources/{id}/graph")
def graph(id: UUID, user: User, db: DB):
    source = db.execute("""SELECT s.id,s.title,s.kind,count(c.ordinal) AS passages,
        count(*) FILTER (WHERE c.embedding IS NOT NULL AND c.embedding_version=%s) AS indexed
        FROM sources s LEFT JOIN source_chunks c ON (c.owner,c.source_id)=(s.owner,s.id)
        WHERE s.owner=%s AND s.id=%s GROUP BY s.owner,s.id""", (VERSION, user, id)).fetchone()
    if not source:
        raise HTTPException(404, "This source could not be found.")
    focus = db.execute("""WITH numbered AS (
        SELECT ordinal,passage,ntile(%s) OVER (ORDER BY ordinal) AS band FROM source_chunks WHERE owner=%s AND source_id=%s
    ) SELECT DISTINCT ON (band) ordinal,passage FROM numbered ORDER BY band,ordinal""",
        (SAMPLES, user, id)).fetchall()
    title = Signals(source["title"])
    vector = vector_neighbors(db, user, id) if source["indexed"] else []
    ordinals = {row["ordinal"] for row in focus}
    additional = sorted({row["focal"] for row in vector} - ordinals)[:SAMPLES]
    if additional:
        focus.extend(db.execute("""SELECT ordinal,passage FROM source_chunks
            WHERE owner=%s AND source_id=%s AND ordinal=ANY(%s::int[]) ORDER BY ordinal""",
            (user, id, additional)).fetchall())
        ordinals.update(additional)
    focal = segment(focus)
    frequency = Counter(word for _, signals in focal for word in signals.important)
    terms = sorted(title.important) + [word for word, _ in frequency.most_common(25)]
    terms = [word for word in dict.fromkeys(terms) if word.isalnum()][:36]
    groups = {}
    if terms or vector:
        # OR expands retrieval only. Independent passage evidence determines whether a link is shown.
        query = " | ".join(terms) or "''"
        for row in candidate_passages(db, user, id, query, vector, sorted(ordinals)):
            groups.setdefault(row["source_id"], []).append(row)
    related = {sid: segment(rows) for sid, rows in groups.items()}
    corpus_frequency = Counter(word for group in related.values()
                               for word in set().union(*(signals.important for _, signals in group)))
    edges = []
    for source_id, passages in related.items():
        other = groups[source_id][0]
        edge = verify_relation(title, Signals(other["title"]), focal, passages, corpus_frequency, len(related))
        if edge:
            edge["source"] = {"id": source_id, "title": other["title"], "kind": other["kind"]}
            edges.append(edge)
    edges.sort(key=lambda edge: (-edge["rank"], str(edge["source"]["id"])))
    return {
        "source": source, "connections": edges[:MAX_NEIGHBORS],
        "indexing": bool(os.getenv("QWEN_EMBEDDINGS_URL") and source["indexed"] < source["passages"]),
    }
