"""Shared boundaries for excerpts displayed as source evidence."""

import re
from collections import defaultdict

# A single newline may be a wrapped PDF line. Keep it with its sentence.
BREAK = re.compile(r"(?<=[.!?])\s+|(?<=[。！？])|\n[ \t\r]*\n+")
QUALIFIER = re.compile(
    r"(?:but|however|except|unless|instead|only|provided|otherwise|in fact|in contrast|"
    r"this (?:only|does|is|applies|requires)|that (?:only|does|is|applies)|"
    r"(?:(?:this|that|the) (?:proposal|design|approach|choice|setting|option|claim|assumption)|this|that|it) "
    r"(?:was|were|has been|had been|is (?:no longer|only|not|false|incorrect)|failed|applies only)|"
    r"not|never in|correction|actually|in production|in practice|in reality|in tests?|for tests? only|"
    r"in (?:testing|staging|development)|on the other hand|with the exception of)\b", re.I)
ABBREVIATION = re.compile(r"\b(?:e\.g|i\.e|etc|vs|fig|no|mr|dr)\.$", re.I)


def statement_spans(text):
    """Keep original offsets even when identical sentences occur more than once."""
    start = 0
    for boundary in BREAK.finditer(text):
        if (ABBREVIATION.search(text, max(start, boundary.start()-12), boundary.start())
                or QUALIFIER.match(text, boundary.end())):
            continue
        if text[start:boundary.start()].strip():
            yield start, boundary.start()
        start = boundary.end()
    if text[start:].strip():
        yield start, len(text)


def unsafe_boundary(left, right):
    if QUALIFIER.match(right.lstrip()) or ABBREVIATION.search(left.rstrip()):
        return True
    return (not left.rstrip().endswith((".", "!", "?", "。", "！", "？", "…"))
            and not re.search(r"\n\s*\n\s*$", left))


def complete_spans(passages, key):
    """Skip both halves of a hard chunk split or a cross-passage qualification."""
    result = {}
    previous = []
    previous_text = ""
    for passage in passages:
        text = passage[key]
        parts = list(statement_spans(text))
        if (previous_text and parts and passage["ordinal"] - 1 in result
                and unsafe_boundary(previous_text, text)):
            if previous:
                previous.pop()
            parts.pop(0)
        result[passage["ordinal"]] = parts
        previous, previous_text = parts, text
    return result


def complete_statements(passages, key):
    spans = complete_spans(passages, key)
    return {p["ordinal"]: [p[key][start:end].strip() for start, end in spans[p["ordinal"]]]
            for p in passages}


def neighboring_statements(db, owner, targets):
    """Check sparse search hits against adjacent passages before displaying evidence."""
    if not targets:
        return {}
    grouped = defaultdict(list)
    ids, ordinals = zip(*targets)
    for row in db.execute("""SELECT DISTINCT c.source_id,c.ordinal,c.passage
        FROM source_chunks c JOIN unnest(%s::uuid[],%s::integer[]) AS wanted(id,n)
          ON c.source_id=wanted.id AND c.ordinal BETWEEN wanted.n-1 AND wanted.n+1
        WHERE c.owner=%s ORDER BY c.source_id,c.ordinal""", (list(ids), list(ordinals), owner)):
        grouped[row["source_id"]].append(row)
    return {sid: complete_statements(rows, "passage") for sid, rows in grouped.items()}
