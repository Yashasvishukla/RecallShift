import os
import re
from collections import Counter
from uuid import UUID

from fastapi import APIRouter, HTTPException
from psycopg.types.json import Jsonb

from .auth import DB, User
from .comparison_summary import choice_label, ranked_pair, reference_topics
from .embeddings import VERSION
from .evidence import neighboring_statements, statement_spans
from .reading import COMMON, SENTENCE
from .usage import split_context

router = APIRouter()
MAX_NEIGHBORS = 6
SAMPLES = 16
CANDIDATES = 40
NEIGHBOR_DEPTH = 24
WORD = re.compile(r"[^\W_][\w-]*", re.UNICODE)
GENERIC = COMMON | set(
    "across application applications article basic based build chapter code component content "
    "context data design designed high-level low-level interview requirement different documentation example feature framework general getting guide information "
    "input install introduction library model output overview pattern process product project "
    "protocol result section server service software standard start system technology tool using version "
    "success failure successful response request return status".split()
)
PHRASE_BOUNDARY = COMMON | set("a an as at be by do go he if in is it me my no of on or so to up us we".split())
CONDITION = re.compile(r"^if\b|\b(?:only if|only when|must|cannot|unless|requires?)\b", re.I)
APPLICATION = re.compile(r"\b(?:used (?:to|for|in)|for example|applied (?:to|in)|use case)\b", re.I)
MECHANISM = re.compile(r"\b(?:works by|operates by|is implemented by|achieves [^.;]+ by)\b", re.I)
DEFINITION = re.compile(r"^\s+(?:(?:is|are) (?:a|an|the|defined as)|means|refers to|stands for)\b", re.I)
PREDICATE = re.compile(r"\s+(?:is (?:a|an|defined as)|means|refers to|works by|requires?|enables?|allows?|is used (?:for|to))\b", re.I)
QUOTE_LIMIT = 360
ATTACHED_LIMIT = re.compile(
    r"^(?:(?:the|a) (?:trade[ -]off|downside|limitation|cost) (?:is|of this)|"
    r"(?:with|under|in) this (?:approach|design|configuration),? .{0,85}?\b(?:must|cannot|requires?|only)\b|"
    r"this (?:approach|design|configuration|choice) (?:requires?|adds|costs|limits|cannot|depends on))\b", re.I)
DETAIL_AFTER_TOPIC = (
    ("Definition", r"(?:is|are) (?:defined as |(?=an? |the ))|refers? to |means? "),
    ("Requirement", r"(?:requires?|must) "),
    ("Mechanism", r"(?:works?|operates?) by "),
    ("Use", r"(?:is|are) used (?:for|to) |(?:lets?|allows?|enables?) "),
)


def comparison_detail(line, start, end):
    # Strip only a simple subject and its predicate. Keep qualifiers and negation in the claim.
    if line[:start].strip().lower() not in {"", "a", "an", "the"}:
        return None
    tail = line[end:].lstrip()
    for label, pattern in DETAIL_AFTER_TOPIC:
        match = re.match(pattern, tail, re.I)
        if match:
            text = tail[match.end():]
            if len(text.split()) >= 2:
                return {"label": label, "text": text}
    return None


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
        self.subjects = set()
        self.named_tools = {normalize(m[1]) for m in re.finditer(
            r"\b(?:uses?|adopts?|implements?) (?:an? |the )?([A-Z][\w-]+) (?:to|for)\b", text)}
        for sentence in SENTENCE.split(text):
            predicate = PREDICATE.search(sentence)
            if predicate:
                subject = re.sub(r"^(?:a|an|the)\s+", "", sentence[:predicate.start()].strip(), flags=re.I)
                term = tuple(map(normalize, WORD.findall(subject)))
                if 2 <= len(term) <= 4 and len(set(term) & self.important) >= 2:
                    self.subjects.add(term)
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
        ) n
    ), distinct_chunks AS (
        SELECT DISTINCT ON (source_id,ordinal) * FROM neighbors ORDER BY source_id,ordinal,distance,focal
    ), best AS (
        SELECT *,row_number() OVER (PARTITION BY source_id ORDER BY distance,ordinal) AS rank
        FROM distinct_chunks
    )
    SELECT source_id,focal,ordinal,1-distance AS score FROM best WHERE rank<=4
        ORDER BY rank,distance,source_id LIMIT %s""",
        (SAMPLES, owner, source_id, VERSION, owner, source_id, VERSION, NEIGHBOR_DEPTH, 4*CANDIDATES)).fetchall()


def candidate_passages(db, owner, source, query, vector, focus_ordinals):
    ids = list(dict.fromkeys(row["source_id"] for row in vector))[:CANDIDATES]
    pairs = {str(id): [row["ordinal"] for row in vector if row["source_id"] == id] for id in ids}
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
                ((%s::jsonb->c.source_id::text) @> to_jsonb(ARRAY[c.ordinal])) DESC NULLS LAST,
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
        (query, owner, source, CANDIDATES, ids, Jsonb(pairs),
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


def quote_words(line):
    return tuple(word.casefold() for word in WORD.findall(line))


def evidence_excerpt(row, term, exclude=()):
    text = row["passage"]
    options = []
    for fragment in SENTENCE.split(text):
        line = fragment.strip()
        tokens = quote_words(line)
        if (len(tokens) < 4 or tokens in exclude or
                (not line.endswith((".", "!", "?")) and not CONDITION.search(line)
                 and not PREDICATE.search(line) and len(tokens) < 9)):
            continue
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
        "detail": comparison_detail(line, start, end) if left == 0 and right == len(line) else None,
        "context": text,
    }


def shared_detail(focus, related, term):
    # Only describe a second point of overlap if it appears in both displayed quotes.
    left, right = Signals(focus["quote"]), Signals(related["quote"])
    candidates = [phrase for phrase in left.phrases.keys() & right.phrases.keys()
                  if set(phrase).isdisjoint(term) and len(set(phrase) & left.important) >= 2]
    for phrase in sorted(candidates, key=lambda p: (len(p), p)):
        span = topic_span(focus["quote"], phrase)
        if span and topic_span(related["quote"], phrase):
            return focus["quote"][span[0]:span[1]]
    return None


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
                if not (set(term) & shared or (len(term) >= 3 and title_support == 2 and other_context)):
                    continue
                independent = left_counts[term] > 1 and right_counts[term] > 1
                if len(term) >= 2:
                    # Boilerplate can occur in many passages. A term outside both titles needs
                    # corroboration from repeated content, surrounding terms and the vectors.
                    shared_subject = term in left_signals.subjects and term in right_signals.subjects
                    accepted = title_support == 2 or (shared_subject and content_support >= 2) or bool(content_support and (
                        (title_support == 1 and other_context and (cosine >= 0.80 or set(term) & common_title_terms))
                        or (independent and other_context >= 2 and cosine >= 0.83)
                    ))
                else:
                    # A title word can be a homonym. A vector score cannot clear this rule by itself.
                    name = left_signals.mention(term)
                    identifier = bool(re.search(r"[a-z][A-Z]", name))
                    named_use = term[0] in left_signals.named_tools & right_signals.named_tools
                    accepted = named_use or (bool(other_context) and (title_support == 2 or (identifier and content_support)))
                if accepted:
                    score = 4 * title_support + 2 * content_support + len(term) + min(other_context, 4)
                    score += int(independent) + 2 * cosine
                    options.append((score, term, a, b, similarity))
    for score, term, a, b, similarity in sorted(options, key=lambda option: (option[0], option[1]), reverse=True):
        focus_excerpt = evidence_excerpt(a, term)
        if not focus_excerpt:
            continue
        related_excerpt = evidence_excerpt(b, term, {quote_words(focus_excerpt["quote"])})
        if not related_excerpt:
            # The best focal sentence may be boilerplate also present in the other source.
            related_excerpt = evidence_excerpt(b, term)
            if related_excerpt:
                focus_excerpt = evidence_excerpt(a, term, {quote_words(related_excerpt["quote"])})
        if not focus_excerpt or not related_excerpt or quote_words(focus_excerpt["quote"]) == quote_words(related_excerpt["quote"]):
            continue
        if len(term) == 1:
            focus_context = Signals(focus_excerpt["quote"])
            related_context = Signals(related_excerpt["quote"])
            if not ((focus_context.important & related_context.important) - set(term)
                    or term[0] in focus_context.named_tools & related_context.named_tools):
                continue
        names = [focus_excerpt["match"], related_excerpt["match"]]
        names.extend(title.mention(term) for title in (left_title, right_title) if title.contains(term))
        return {
            "topic": min(names, key=lambda name: (len(name), name.casefold(), name)), "rank": score,
            "similarity": round(similarity, 3) if similarity is not None else None,
            "shared_detail": shared_detail(focus_excerpt, related_excerpt, term),
            "evidence": {"focus": focus_excerpt, "related": related_excerpt},
        }
    return None


def supported_topics(db, owner, focus_id, edges):
    """Check selected quotes against the real adjacent chunks, including unsampled ones."""
    if not edges:
        return []
    targets = {(sid, edge["evidence"][side]["ordinal"]) for edge in edges
               for side, sid in (("focus", focus_id), ("related", edge["source"]["id"]))}
    complete = neighboring_statements(db, owner, targets)
    supported = []
    for edge in edges:
        for side, sid in (("focus", focus_id), ("related", edge["source"]["id"])):
            excerpt = edge["evidence"][side]
            quote = excerpt["quote"]
            parts = [part for part in complete[sid][excerpt["ordinal"]] if quote in part]
            if len(parts) != 1 or len(parts[0]) > 700 or parts[0].count(quote) != 1:
                break
            if parts[0] != quote:
                prefix, _, suffix = parts[0].partition(quote)
                excerpt.update(quote=parts[0], before=prefix + excerpt["before"], after=excerpt["after"] + suffix,
                               leading_cut=False, trailing_cut=False, aspect=None, detail=None)
        else:
            pair = edge["evidence"]
            if quote_words(pair["focus"]["quote"]) != quote_words(pair["related"]["quote"]):
                supported.append(edge)
                if len(supported) == MAX_NEIGHBORS:
                    break
    return supported


@router.get("/sources/{id}/graph/topics")
def shared_topics(id: UUID, user: User, db: DB):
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
        "source": source, "connections": supported_topics(db, user, id, edges),
        "indexing": bool(os.getenv("QWEN_EMBEDDINGS_URL") and source["indexed"] < source["passages"]),
    }


@router.get("/sources/{id}/graph")
def graph(id: UUID, user: User, db: DB):
    return graph_for_source(id, user, db)


@router.get("/graph/reference")
def reference(user: User, db: DB, topic: str | None = None):
    """Open a supported contrast even when the newest reading stands alone."""
    if match := ranked_pair(db, user, include_transports=True, topic=topic):
        primary, peer = match["ids"]
        return graph_for_source(primary, user, db, preferred_peer=peer, preferred_topic=match["topic"], topic=topic)
    if topic is not None:
        return None
    latest = db.execute("""SELECT id FROM sources WHERE owner=%s ORDER BY
        EXISTS (SELECT 1 FROM source_chunks c WHERE (c.owner,c.source_id)=(sources.owner,sources.id)) DESC,
        created_at DESC,id LIMIT 1""", (user,)).fetchone()
    return graph_for_source(latest["id"], user, db) if latest else None


@router.get("/graph/reference/topics")
def graph_reference_topics(user: User, db: DB):
    return reference_topics(db, user)


def attached_limit(passage, end, base):
    """Only surface a complete, directly attached trade-off from the same paragraph."""
    suffix = passage[end:]
    remainder = suffix.lstrip()
    spacing = suffix[:len(suffix) - len(remainder)]
    if (not passage[:end].endswith((".", "!")) or not spacing or re.search(r"\n\s*\n", spacing)
            or not ATTACHED_LIMIT.match(remainder)):
        return None
    span = next(statement_spans(remainder), None)
    if span is None:
        return None
    quote = remainder[:span[1]].rstrip()
    if not quote.endswith((".", "!")) or len(quote) > QUOTE_LIMIT:
        return None
    start = base + end + len(spacing)
    return {"quote": quote, "quote_start": start, "quote_end": start + len(quote)}


def graph_for_source(id, user, db, *, preferred_peer=None, preferred_topic=None, topic=None):
    source = db.execute("""SELECT s.id,s.title,s.kind,count(c.ordinal) AS passages,
        count(c.embedding) FILTER (WHERE c.embedding_version=%s) AS indexed
        FROM sources s LEFT JOIN source_chunks c ON (c.owner,c.source_id)=(s.owner,s.id)
        WHERE s.owner=%s AND s.id=%s GROUP BY s.owner,s.id""", (VERSION, user, id)).fetchone()
    if not source:
        raise HTTPException(404, "This source could not be found.")
    pending = db.execute("SELECT 1 FROM import_jobs WHERE owner=%s AND design_backfill LIMIT 1", (user,)).fetchone()
    # Select a witness only when the source makes one unambiguous choice for this facet.
    # Bound output after verifying both sides, so popular mentions cannot crowd out a real comparison.
    rows = db.execute("""WITH rebuilding AS (
        SELECT source_id FROM import_jobs WHERE owner=%s AND design_backfill
    ), focus AS (
        SELECT topic,facet,min(choice) AS choice,max(context_rank) AS quality FROM design_facts WHERE owner=%s AND source_id=%s
        AND source_id NOT IN (SELECT source_id FROM rebuilding)
        AND (%s::text IS NULL OR topic=%s)
        GROUP BY topic,facet HAVING min(choice)=max(choice)
    ), paired AS (
        SELECT p.source_id,p.topic,p.facet,f.choice AS left_choice,min(p.choice) AS right_choice,
            max(f.quality)+max(p.context_rank) AS quality
        FROM focus f JOIN design_facts p USING(topic,facet) WHERE p.owner=%s AND p.source_id<>%s
        AND p.source_id NOT IN (SELECT source_id FROM rebuilding)
        GROUP BY p.source_id,p.topic,p.facet,f.choice HAVING min(p.choice)=max(p.choice)
    ), subjects AS (
        SELECT source_id,topic,count(*) FILTER (WHERE left_choice<>right_choice) AS differences,
            bool_or(facet='Role' AND left_choice<>right_choice) AS role_difference,
            max(quality) FILTER (WHERE left_choice<>right_choice) AS quality,
            count(*) AS dimensions FROM paired GROUP BY source_id,topic HAVING bool_or(left_choice<>right_choice)
    ), ranked AS (
        SELECT *,row_number() OVER (PARTITION BY source_id ORDER BY
            (source_id=%s::uuid AND topic=%s::text) DESC NULLS LAST,role_difference DESC,quality DESC,
            differences DESC,dimensions DESC,topic) AS pos
        FROM subjects
    ), peers AS (
        SELECT source_id,role_difference,quality,differences,dimensions FROM ranked WHERE pos=1
        ORDER BY (source_id=%s::uuid) DESC NULLS LAST,role_difference DESC,quality DESC,differences DESC,dimensions DESC,source_id LIMIT %s
    ) SELECT s.id,s.title,s.kind,p.topic,p.facet,p.left_choice<>p.right_choice AS differs,r.differences,r.dimensions,
        p.left_choice,p.right_choice,
        a.detail AS left_detail,a.ordinal AS left_ordinal,a.quote_start AS left_start,a.quote_end AS left_end,
        b.detail AS right_detail,b.ordinal AS right_ordinal,b.quote_start AS right_start,b.quote_end AS right_end,
        ca.passage AS left_context,ca.page AS left_page,ca.start_offset AS left_base,
        cb.passage AS right_context,cb.page AS right_page,cb.start_offset AS right_base
        FROM peers JOIN sources s ON s.owner=%s AND s.id=peers.source_id
        JOIN ranked r ON r.source_id=s.id AND r.pos<=4 JOIN paired p ON (p.source_id,p.topic)=(r.source_id,r.topic)
        CROSS JOIN LATERAL (SELECT * FROM design_facts WHERE owner=s.owner AND source_id=%s
            AND topic=p.topic AND facet=p.facet ORDER BY context_rank DESC,quote_end-quote_start,ordinal,quote_start LIMIT 1) a
        CROSS JOIN LATERAL (SELECT * FROM design_facts WHERE owner=s.owner AND source_id=s.id
            AND topic=p.topic AND facet=p.facet ORDER BY context_rank DESC,quote_end-quote_start,ordinal,quote_start LIMIT 1) b
        JOIN source_chunks ca ON (ca.owner,ca.source_id,ca.ordinal)=(a.owner,a.source_id,a.ordinal)
        JOIN source_chunks cb ON (cb.owner,cb.source_id,cb.ordinal)=(b.owner,b.source_id,b.ordinal)
        ORDER BY (s.id=%s::uuid) DESC NULLS LAST,peers.role_difference DESC,peers.quality DESC,peers.differences DESC,
            peers.dimensions DESC,s.id,r.pos,
            (p.left_choice<>p.right_choice) DESC,
            CASE p.facet WHEN 'Role' THEN 0 WHEN 'Workload' THEN 1 WHEN 'Delivery method' THEN 2
                WHEN 'Storage structure' THEN 3 WHEN 'Access pattern' THEN 4 WHEN 'Topic layout' THEN 5
                WHEN 'Partition key' THEN 6 WHEN 'TTL' THEN 7 ELSE 8 END,p.facet""",
        (user, user, id, topic, topic, user, id, preferred_peer, preferred_topic, preferred_peer,
         MAX_NEIGHBORS, user, id, preferred_peer)).fetchall()

    def evidence(row, side):
        base, start, end, passage = (row[f"{side}_{key}"] for key in ("base", "start", "end", "context"))
        quote = passage[start-base:end-base]
        return {"ordinal": row[f"{side}_ordinal"], "page": row[f"{side}_page"],
                "quote_start": start, "quote_end": end, "start_offset": base, "quote": quote,
                "choice": choice_label(row["facet"], row[f"{side}_choice"]),
                "detail": row[f"{side}_detail"], "context": passage, **split_context(quote),
                "limit": attached_limit(passage, end-base, base)}

    edges = {}
    subjects = {}
    boundary_limits = []
    for row in rows:
        peer, topic = row["id"], row["topic"]
        pair = {"focus": evidence(row, "left"), "related": evidence(row, "right")}
        if peer not in edges:
            edges[peer] = {"source": {key: row[key] for key in ("id", "title", "kind")},
                           "topic": topic, "evidence": pair, "comparisons": []}
        if (peer, topic) not in subjects:
            subject = {"topic": topic, "evidence": pair, "points": []}
            edges[peer]["comparisons"].append(subject)
            subjects[peer, topic] = subject
        points = subjects[peer, topic]["points"]
        if len(points) < 6:
            points.append({"facet": row["facet"], "differs": row["differs"], "evidence": pair})
            for side, source_id in (("focus", id), ("related", peer)):
                excerpt = pair[side]
                limit = excerpt["limit"]
                if limit and not excerpt["context"][limit["quote_end"] - excerpt["start_offset"]:].strip():
                    boundary_limits.append((source_id, excerpt))
    if boundary_limits:
        targets = {(source_id, excerpt["ordinal"]) for source_id, excerpt in boundary_limits}
        statements = neighboring_statements(db, user, targets)
        for source_id, excerpt in boundary_limits:
            if excerpt["limit"]["quote"] not in statements[source_id][excerpt["ordinal"]]:
                excerpt["limit"] = None
    return {"source": source, "connections": list(edges.values()), "indexing": bool(pending)}
