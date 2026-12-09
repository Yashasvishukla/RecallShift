"""Extractive technology comparisons. Every answer point is text from one source."""
import re
from typing import Annotated
from uuid import uuid5

from fastapi import APIRouter, Query

from .auth import DB, User
from .connections import add_concept

router = APIRouter()
PAGE_SIZE = 20
REASON = re.compile(r"\b(because|so that|in order to|to (?:avoid|allow|reduce|prevent)|therefore|this (?:allows|reduces|avoids|lets|prevents|ensures))\b", re.I)
CONDITION = re.compile(r"\b(must|requires?|required|only (?:if|when)|unless|cannot|can't|limited to|however|otherwise|if|when)\b", re.I)
BREAK = re.compile(r"[\r\n]+|(?<=[.!?;])\s+|\s+(?=(?:because|so that|in order to|unless|only when)\b)", re.I)
ACTION = re.compile(r"\b(use[sd]?|using|rel(?:y|ies) on|(?:deliver|stream|route|connect|push|send|publish|subscribe|partition|implement|consume|buffer|store|hold|keep|retry|replay|dispatch|require|support|maintain|carry|carries|handle)s?)\b", re.I)
DEFINITION = re.compile(
    r"(?:an? |the )?(?P<term>\w[\w.+/#-]*(?:[ -]\w[\w.+/#-]*){0,5}) "
    r"(?:is (?:defined as |an? |the )|refers to )\S[^\r\n]*[.!?]", re.I,
)
SENTENCES = re.compile(r"\S[^\r\n]*?[.!?](?=\s|$)")
GENERIC_SUBJECTS = {"it", "this", "that", "there", "here", "one", "everything", "problem", "issue", "goal", "result"}


def stated_product(quote, technology):
    # Only attribute an explicit "Name uses Technology" construction. Other
    # constructions still retain their full statement and source location.
    name = r"web[ -]?sockets?" if technology == "WebSocket" else re.escape(technology)
    match = re.match(r"([A-Z][\w.-]*)\s+(?:uses|used|adopts|implements)\s+"
                     rf"(?i:(?:an? |the )?(?:apache )?{name})\b", quote)
    if match and match[1] not in {"It", "This", "That", "One"}:
        return match[1]
    return None


def answer_points(quote):
    points = []
    for clause in BREAK.split(quote):
        clause = clause.strip()
        if clause:
            label = "Rationale" if REASON.search(clause) else "Constraint" if CONDITION.search(clause) else "Source statement"
            points.append({"label": label, "text": clause})
    return points


# Offsets are zero-based in the extracted page, including for Unicode text.
EVIDENCE = """
    SELECT t.source_id,t.ordinal,t.technology,t.quote_start,t.quote_end,c.page,s.kind,s.title,
           substr(c.passage,t.quote_start-c.start_offset+1,t.quote_end-t.quote_start) AS quote
    FROM technology_contexts t JOIN source_chunks c USING(owner,source_id,ordinal)
    JOIN sources s ON (s.owner,s.id)=(t.owner,t.source_id)
"""


@router.get("/graph/technologies")
def technologies(user: User, db: DB):
    return db.execute("""SELECT technology,count(*) AS mentions,count(DISTINCT source_id) AS sources
        FROM technology_contexts WHERE owner=%s GROUP BY technology
        ORDER BY count(DISTINCT source_id) DESC,technology""", (user,)).fetchall()


@router.get("/graph/contexts")
def contexts(technology: Annotated[str, Query(min_length=1, max_length=100)], user: User, db: DB,
             offset: Annotated[int, Query(ge=0)] = 0):
    rows = db.execute(EVIDENCE + """ WHERE t.owner=%s AND t.technology=%s
        ORDER BY row_number() OVER (PARTITION BY t.source_id ORDER BY t.ordinal,t.quote_start),
            s.created_at DESC,t.source_id LIMIT %s OFFSET %s""",
        (user, technology, PAGE_SIZE + 1, offset)).fetchall()
    return {"items": [{**row, "product": stated_product(row["quote"], technology),
                       "points": answer_points(row["quote"])} for row in rows[:PAGE_SIZE]],
            "more": len(rows) > PAGE_SIZE}


def schedule_source(db, key):
    # Group co-mentions into one prompt per evidence span. Skip bare glossary entries.
    rows = db.execute("""SELECT ordinal,quote_start,quote_end,title,quote,
        string_agg(technology,', ' ORDER BY technology) AS technologies FROM (""" + EVIDENCE + """
        WHERE t.owner=%s AND t.source_id=%s) e
        GROUP BY ordinal,quote_start,quote_end,title,quote ORDER BY ordinal,quote_start""", key).fetchall()
    seen = set()
    prompts = {}
    for row in rows:
        quote = row["quote"]
        if quote in seen or not ACTION.search(quote) or len(quote.split()) < 4:
            continue
        seen.add(quote)
        item = uuid5(key[1], f'context:{row["ordinal"]}:{row["quote_start"]}')
        product = stated_product(quote, row["technologies"])
        subject = f'{product} and {row["technologies"]}' if product else row["technologies"]
        prompts[subject] = prompts.get(subject, 0) + 1
        location = f' (example {prompts[subject]})' if prompts[subject] > 1 else ''
        prompt = (f'In “{row["title"]}”{location}, what does the source say about {subject}? '
                  'Recall its role, the stated reason and any operating constraint.')
        add_concept(db, key[0], item, key[1], prompt, quote, row["ordinal"])
    if not seen:
        schedule_definition(db, key)


def schedule_definition(db, key):
    # Admit one explicit definition when the technology vocabulary yields no card.
    for row in db.execute("""SELECT c.ordinal,c.start_offset,c.passage,s.title FROM source_chunks c
        JOIN sources s ON (s.owner,s.id)=(c.owner,c.source_id)
        WHERE c.owner=%s AND c.source_id=%s ORDER BY c.ordinal""", key):
        for sentence in SENTENCES.finditer(row["passage"]):
            quote = sentence[0]
            match = DEFINITION.fullmatch(quote) if 24 <= len(quote) <= 500 else None
            if match and match["term"].split()[0].casefold() not in GENERIC_SUBJECTS:
                offset = row["start_offset"] + sentence.start()
                item = uuid5(key[1], f'definition:{row["ordinal"]}:{offset}')
                prompt = f'How does “{row["title"]}” define {match["term"]}?'
                add_concept(db, key[0], item, key[1], prompt, quote, row["ordinal"])
                return
