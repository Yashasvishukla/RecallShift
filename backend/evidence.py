"""Shared boundaries for excerpts displayed as source evidence."""

import re
from collections import defaultdict

# A single newline may be a wrapped PDF line. Keep it with its sentence.
LIST_MARKER = re.compile(r"(?:[-*•‣–]|\d{1,3}[.)])[ \t]+")
BREAK = re.compile(r"(?<=[.!?])\s+|(?<=[。！？])|\n[ \t\r]*\n+|\n[ \t]*(?=" + LIST_MARKER.pattern + ")")
QUALIFIER = re.compile(
    r"(?:but|however|except|unless|instead|only|provided|otherwise|in fact|in contrast|"
    r"this (?:only|does|is|applies|requires)|that (?:only|does|is|applies)|"
    r"(?:(?:this|that|the) (?:proposal|design|approach|choice|setting|option|claim|assumption)|this|that|it) "
    r"(?:was|were|has been|had been|is (?:no longer|only|not|false|incorrect)|failed|applies only)|"
    r"not|never in|correction|actually|in production|in practice|in reality|in tests?|for tests? only|"
    r"in (?:testing|staging|development)|on the other hand|with the exception of|"
    r"(?:that|this|it) (?:never|failed|changed|stopped)|(?:we|they) (?:later )?(?:rejected|abandoned|replaced|stopped|"
    r"chose against|decided against|ruled out|retracted|withdrew)|"
    r"(?:the )?(?:claim|statement|description) (?:above )?(?:is|was) (?:wrong|false|incorrect))\b", re.I)
ABBREVIATION = re.compile(r"\b(?:e\.g|i\.e|etc|vs|fig|no|mr|dr)\.$", re.I)
SCOPE_HEADING = re.compile(
    r"(?:^|\n)[ \t#]*(?:(?:rejected|proposed|hypothetical|obsolete|deprecated|former|abandoned|test.only|staging|"
    r"alternative|example|prototype|previous|legacy|future) (?:design|implementation|architecture|approach|plan|setup|configuration)"
    r"|examples?|proposals?|alternatives?|staging(?: only)?|testing|rejected|hypothetical|previously|for example)"
    r"[ \t]*[:.]?\s*$", re.I)


def statement_spans(text):
    """Keep original offsets even when identical sentences occur more than once."""
    start = 0
    for boundary in BREAK.finditer(text):
        # A numbered list marker isn't a complete sentence. Keep a qualifying
        # bullet attached even when the author put it on its own line.
        marker = LIST_MARKER.match(text, boundary.end())
        if (ABBREVIATION.search(text, max(start, boundary.start()-12), boundary.start())
                or LIST_MARKER.fullmatch(text, start, boundary.end())
                or QUALIFIER.match(text, marker.end() if marker else boundary.end())):
            continue
        if text[start:boundary.start()].strip():
            yield start, boundary.start()
        start = boundary.end()
    if text[start:].strip():
        yield start, len(text)


def unsafe_boundary(left, right):
    right = right.lstrip()
    marker = LIST_MARKER.match(right)
    if (QUALIFIER.match(right, marker.end() if marker else 0)
            or ABBREVIATION.search(left.rstrip()) or SCOPE_HEADING.search(left)):
        return True
    if marker and left.endswith("\n") and LIST_MARKER.match(left.rstrip().split("\n")[-1].lstrip()):
        return False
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
