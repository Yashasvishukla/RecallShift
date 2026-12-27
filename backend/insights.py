"""Find explicit shared concepts and display the original, attributed statements."""
import hashlib
import re
from collections import defaultdict
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query

from .auth import DB, User
from .comparison_summary import comparisons, featured_contrast
from .design_comparisons import ALIASES, GENERIC, SCOPED_EXAMPLE, bound_use, denied_topics, spelling
from .knowledge_comparison import mechanism_key
from .reading import COMMON, revision_material
from .usage import SCENARIO, split_context

router = APIRouter(prefix="/reading/insights")
PAGE_SIZE = 10

# Only accept a subject with an informative predicate or a named object with
# an explicit application. A shared word in two titles or inventories is weak
# evidence, even when the passages have very similar embeddings.
TERM = r"[\w+#.-]+(?:[ \t]+[\w+#.-]+){0,4}?"
APPLICATION = re.compile(
    rf"\b(?:uses?|using|adopts?|applies|apply|implements?|rel(?:y|ies) on)\s+(?:(?:an?|the) )?"
    rf"(?P<term>{TERM})\s+(?:to|as|for|in order to|so that|because)\s+\S+", re.I)
SUBJECT = re.compile(
    rf"^(?:(?:the|an?|our) )?(?P<term>{TERM})\s+(?:is used (?:to|for|as)|(?:acts?|serves?) as|is (?:an?|the|defined as)|"
    r"refers to|means|works by|operates by|requires?|enables?|allows?|reduces?|prevents?|"
    r"stores?|caches?|buffers?|publish(?:es)?|delivers?|streams?|routes?|records?|replicates?|"
    r"partitions?|provides?|keeps?|tracks?|processes?|measures?|predicts?|explains?|"
    r"helps?|improves?|increases?|converts?|transforms?|absorbs?|produces?|expires? after|uses?)\s+\S+", re.I)
UNSAFE = re.compile(
    r"\b(?:not|never|no longer|doesn.t|don.t|didn.t|won.t|isn.t|can.t|cannot|could|might|may|would|should|"
    r"consider\w*|previously|formerly|(?<!is )(?<!are )used to|plan(?:s|ned)? to|propos\w*|hypothetical|"
    r"will use|shall use|future|planned|if|whether|possibly|intends? to|potential\w*|"
    r"can (?:also |either )?(?:use|be used|adopt|implement)|imagine|suppose|suggest\w*|"
    r"(?:instead|rather) (?:of|than)|either|or|avoid(?:ed|ing)? using|without using|"
    r"reject\w*|discard\w*|replac\w*|abandon\w*|incorrect|false|correction|deprecated|"
    r"glossary|mentions?|alternatives?|recommend\w*|tutorial|for example)\b|https?://", re.I)
VAGUE = GENERIC | COMMON | set(
    "a an by on in for of to is as at our he she you your we my us new other first second "
    "method approach current product case example reading project team company tool using "
    "use app algorithm software platform model information process solution technique "
    "article author each every one two all based specific different teams methods via over into "
    "language program tools framework databases resources content strategy material techniques "
    "systems general training examples results performance analysis changes requirements components".split())


def concept_name(match, known, *, application=False):
    name = match["term"].strip(".")
    if not name or len(name) > 80:
        return None
    # Canonicalize aliases only within the grammatical subject or object.
    for canonical in sorted(known):
        if spelling(canonical).fullmatch(name):
            return canonical
        if spelling(canonical).match(name) and re.fullmatch(
                r"(?:log|topics?|queue|cluster|streams?|hash|list|sorted set|keys?|connections?)", name.split(" ", 1)[-1], re.I):
            return canonical
    if name.casefold() == "apache kafka":
        return "Kafka"
    for canonical in ALIASES:
        if spelling(canonical).fullmatch(name):
            return canonical
    tokens = name.split()
    if any(token.casefold() in VAGUE or token.isdecimal() for token in tokens):
        return None
    if len(tokens) == 1:
        if not (name.isupper() or re.search("[a-z][A-Z]", name) or
                (application and (name[0].isupper() or len(name) >= 6)) or
                (len(name) >= 8 and not re.search(r"\bis (?:an?|the)\b", match[0], re.I))):
            return None
    return name


def subject_of(quote, known):
    if (len(quote) > 700 or not quote.endswith((".", "!")) or "?" in quote
            or re.search(r"\n\s*\n", quote) or UNSAFE.search(quote) or SCOPED_EXAMPLE.search(quote)):
        return None
    situation = SCENARIO.match(quote)
    line = quote[situation.end(1) + 1:].strip() if situation else quote
    # Match the main clause, not a different technology in the explanation.
    line = re.split(r"(?<=[.!])\s+", line, maxsplit=1)[0]
    if len(line.split()) < 3 or re.match(r"^(?:it|they|their|these|those)\b", line, re.I):
        return None
    main = re.split(r"\s+(?:because|so that|which)\s+", line, maxsplit=1, flags=re.I)[0]
    application = APPLICATION.search(line)
    if application and application.start() >= len(main):
        application = None
    if application:
        return concept_name(application, known, application=True)
    subject = SUBJECT.match(main)
    if subject:
        # The same name can define unrelated things, e.g. two senses of Python.
        if " " not in subject["term"] and re.search(r"\bis (?:an?|the)\b", subject[0], re.I):
            return None
        if topic := concept_name(subject, known):
            return topic
    transports = [name for name in known if bound_use(main, name)]
    if len(transports) == 1:
        return transports[0]
    return None


def witnesses(passages, mentions, conflicts):
    material, _ = revision_material(passages)
    best = {}
    for row in passages:
        ordinal, text = row["ordinal"], row["passage"]
        for quote in material[ordinal]:
            if text.count(quote) != 1:
                continue
            topic = subject_of(quote, mentions.get(ordinal, ()))
            if not topic or topic.casefold() in conflicts:
                continue
            key = " ".join(topic.casefold().split())
            parts = split_context(quote)
            rank = (bool(parts["explanation"]), bool(parts["situation"]), -len(quote))
            if key in best and best[key][0] >= rank:
                continue
            start = text.index(quote)
            signature = hashlib.sha256(mechanism_key(quote).encode()).digest()
            best[key] = rank, (key, topic, ordinal, start, start + len(quote), signature)
    denied = denied_topics(passages, {item[1] for _, item in best.values()})
    return [item for _, item in best.values() if item[1] not in denied]


# A refreshed index can withdraw an old witness. Keep its notification
# receipt, but never count or display a comparison that has lost support.
SUPPORTED = """EXISTS (
    SELECT 1 FROM reading_contexts c WHERE c.owner=i.owner AND c.topic_key=i.topic_key
    AND c.signature IS NOT NULL GROUP BY c.topic_key HAVING count(DISTINCT c.signature)>=2
)"""


@router.get("/unread")
def unread(user: User, db: DB):
    return db.execute("SELECT count(*) AS unread FROM reading_insights i WHERE owner=%s AND read_at IS NULL AND " + SUPPORTED,
                      (user,)).fetchone()


@router.get("")
def inbox(user: User, db: DB, offset: int = Query(0, ge=0)):
    if db.execute("""SELECT 1 FROM import_jobs WHERE owner=%s AND insight_due_at='-infinity'
            AND (status='ready' OR reindex_only) LIMIT 1""", (user,)).fetchone():
        raise HTTPException(409, "Your older readings are being checked. Refresh after the comparison index finishes.")
    rows = db.execute("""WITH page AS (
        SELECT id,topic_key,read_at,updated_at FROM reading_insights i
        WHERE owner=%s AND """ + SUPPORTED + """ ORDER BY updated_at DESC,id LIMIT %s OFFSET %s
    )
    SELECT p.id,p.read_at,p.updated_at,r.topic,s.id AS source_id,s.title,s.kind,r.ordinal,c.page,
           row_number() OVER (PARTITION BY p.id,r.signature ORDER BY r.added_at,s.created_at,s.id) AS copy,
           CASE WHEN r.signature IS NOT NULL THEN substr(c.passage,r.start_pos+1,r.end_pos-r.start_pos) END AS quote
    FROM page p JOIN reading_contexts r ON r.owner=%s AND p.topic_key=r.topic_key
    JOIN sources s ON (s.owner,s.id)=(r.owner,r.source_id)
    JOIN source_chunks c ON (c.owner,c.source_id,c.ordinal)=(r.owner,r.source_id,r.ordinal)
    ORDER BY p.updated_at DESC,p.id,r.added_at DESC,s.created_at DESC,s.id""",
        (user, PAGE_SIZE + 1, offset, user))
    items = {}
    members = defaultdict(set)
    has_more = False
    for row in rows:
        if len(items) == PAGE_SIZE and row["id"] not in items:
            has_more = True
            break
        if row["id"] not in items:
            items[row["id"]] = {**{k: row[k] for k in ("id", "topic", "read_at", "updated_at")},
                                "sources": [], "contexts": []}
        item = items[row["id"]]
        members[item["topic"]].add(row["source_id"])
        item["sources"].append({"id": row["source_id"], "title": row["title"], "kind": row["kind"]})
        if row["copy"] > 1 or row["quote"] is None:
            continue
        item["contexts"].append({
            **{k: row[k] for k in ("source_id", "title", "kind", "ordinal", "page", "quote")},
            **split_context(row["quote"]),
        })
    by_topic = defaultdict(list)
    if members:
        for point in comparisons(db, user, set().union(*members.values()), topics=members):
            by_topic[point["topic"]].append(point)
    for item in items.values():
        item["points"] = by_topic[item["topic"]]
        item["pair"] = featured_contrast(item["points"], item["sources"])
    return {"items": list(items.values()), "has_more": has_more, "page_size": PAGE_SIZE}


@router.post("/{id}/read")
def mark_read(id: UUID, user: User, db: DB):
    result = db.execute("""UPDATE reading_insights SET read_at=coalesce(read_at,now())
        WHERE owner=%s AND id=%s RETURNING read_at""", (user, id)).fetchone()
    if not result:
        raise HTTPException(404, "This comparison has changed or is unavailable. Refresh your inbox.")
    return result
