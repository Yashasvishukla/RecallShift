"""Rank and compare source-supported choices without enumerating every pair."""
import re
from collections import defaultdict

from .design_comparisons import DURATION
from .usage import context_rank, split_context

UNITS = {"ms": "millisecond", "s": "second", "m": "minute", "h": "hour", "d": "day"}
SITUATION = re.compile(r"^(?:when|during|in|for|under) [^,.!?\n]{2,100}(?=, )", re.I)
PRIORITY = {name: i for i, name in enumerate((
    "Topic layout", "Topic creation", "Topic creation time", "Partition key", "Partitions per topic",
    "Consumer groups", "Consumer reads", "Worker batching", "Worker concurrency",
))}


def choice_label(facet, choice):
    if facet != "TTL" or not choice.isdecimal():
        return choice
    ms = int(choice)
    for unit, scale in reversed(DURATION.items()):
        if ms >= scale and ms % scale == 0:
            n = ms // scale
            return f"{n} {UNITS[unit]}{'s' if n != 1 else ''}"
    return "0 milliseconds"


def comparisons(db, owner, ids, *, topics=None, include_gaps=False):
    """One vote per reading per dimension. Never pick the majority *within* a reading.

    For an inbox page, restrict membership to the exact snapshot of each topic
    returned by the page query. A reading may participate in several topics.
    """
    names = list(topics) if topics is not None else None
    rows = db.execute("""WITH ranked AS (
        SELECT owner,source_id,topic,facet,choice,ordinal,quote_start,quote_end,
            min(choice) OVER w <> max(choice) OVER w AS conflicting,
            row_number() OVER (w ORDER BY context_rank DESC,quote_end-quote_start,ordinal,quote_start) AS position
        FROM design_facts f
        WHERE owner=%s AND source_id=ANY(%s::uuid[])
          AND (%s::text[] IS NULL OR topic=ANY(%s::text[]))
        WINDOW w AS (PARTITION BY source_id,topic,facet)
    )
    SELECT f.source_id,f.topic,f.facet,f.choice,f.conflicting,f.ordinal,c.page,
        f.quote_start-c.start_offset AS start_pos,f.quote_end-c.start_offset AS end_pos,
        substr(c.passage,f.quote_start-c.start_offset+1,f.quote_end-f.quote_start) AS quote
    FROM ranked f JOIN source_chunks c USING(owner,source_id,ordinal)
    WHERE f.position=1 AND f.quote_start>=c.start_offset AND f.quote_end<=c.end_offset
    ORDER BY f.topic,f.facet,f.source_id""",
        (owner, list(ids), names, names))
    grouped = defaultdict(lambda: defaultdict(list))
    conflicts = defaultdict(list)
    for row in rows:
        topic, facet, source = row["topic"], row["facet"], row["source_id"]
        if topics is not None and source not in topics[topic]:
            continue
        key = topic, facet
        if row["conflicting"]:
            if include_gaps:
                grouped.setdefault(key, defaultdict(list))
            conflicts[key].append(source)
        elif row["quote"].strip():
            citation = {k: row[k] for k in ("source_id", "ordinal", "page", "quote", "start_pos", "end_pos")}
            if situation := SITUATION.match(row["quote"]):
                citation["situation"] = situation[0]
            grouped[key][row["choice"]].append(citation)

    points = []
    for (topic, facet), choices in grouped.items():
        coverage = sum(map(len, choices.values()))
        if coverage < 2 and not include_gaps:
            continue
        groups = [{"value": choice_label(facet, value), "evidence": evidence}
                  for value, evidence in sorted(choices.items(), key=lambda pair: (-len(pair[1]), pair[0]))]
        points.append({"topic": topic, "facet": facet, "coverage": coverage,
                       "choices": groups, "conflicts": conflicts[topic, facet]})
    # Show the most widely evidenced differences first, then repeated choices.
    return sorted(points, key=lambda p: (len(p["choices"]) == 1, -p["coverage"], p["topic"],
                                         PRIORITY.get(p["facet"], len(PRIORITY)), p["facet"]))


def best_pair(db, owner, focus):
    match = ranked_pair(db, owner, focus)
    if not match:
        return None
    ids = match["ids"]
    labels = {s["id"]: s for s in db.execute(
        "SELECT id,title,kind FROM sources WHERE owner=%s AND id=ANY(%s::uuid[])", (owner, ids))}
    points = comparisons(db, owner, ids, topics={match["topic"]: set(ids)})
    return featured_contrast(points, [labels[sid] for sid in ids], facet=match["facet"])


ELIGIBLE_CHOICES = """SELECT f.source_id,f.topic,f.facet,min(f.choice) AS choice,max(f.context_rank) AS quality
    FROM design_facts f
    WHERE f.owner=%(owner)s AND (%(include_transports)s OR f.topic<>'Client updates')
      AND (%(topic)s::text IS NULL OR f.topic=%(topic)s)
      AND (%(focus)s::uuid IS NULL OR (f.topic,f.facet) IN (
          SELECT topic,facet FROM design_facts WHERE owner=%(owner)s AND source_id=%(focus)s
      ))
      AND f.source_id NOT IN (SELECT source_id FROM import_jobs WHERE owner=%(owner)s AND design_backfill)
    GROUP BY f.source_id,f.topic,f.facet HAVING min(f.choice)=max(f.choice)"""


def reference_topics(db, owner):
    return [row["topic"] for row in db.execute(
        "WITH eligible AS (" + ELIGIBLE_CHOICES + """)
        SELECT DISTINCT topic FROM eligible GROUP BY topic,facet
        HAVING min(choice)<>max(choice) ORDER BY topic""",
        {"owner": owner, "topic": None, "focus": None, "include_transports": True},
    )]


def ranked_pair(db, owner, focus=None, *, include_transports=False, topic=None):
    """Rank distinct values, not all source pairs. A shared term is insufficient.

    Keep the focal reading even if a more recent source says the same thing.
    Filter ambiguous dimensions before restricting the result to two readings.
    """
    return db.execute("WITH eligible AS (" + ELIGIBLE_CHOICES + """), representatives AS (
        -- Look up the timestamp by the complete primary key. A join here
        -- can rescan an owner's entire library once per eligible fact.
        SELECT DISTINCT ON (topic,facet,choice) e.*,
               (SELECT created_at FROM sources WHERE owner=%(owner)s AND id=e.source_id) AS created_at,
               coalesce(e.source_id=%(focus)s,false) AS focused
        FROM eligible e
        ORDER BY topic,facet,choice,focused DESC,quality DESC,created_at DESC,source_id
    ), ranked AS (
        SELECT *,row_number() OVER (PARTITION BY topic,facet ORDER BY focused DESC,quality DESC,
            created_at DESC,source_id) AS position FROM representatives
    )
    SELECT topic,facet,array_agg(source_id ORDER BY position) AS ids
    FROM ranked WHERE position<=2 GROUP BY topic,facet
    HAVING count(*)=2 AND (%(focus)s::uuid IS NULL OR bool_or(focused))
    ORDER BY CASE facet WHEN 'Role' THEN 0 WHEN 'Workload' THEN 1 ELSE 2 END,
        sum(quality) DESC,max(created_at) DESC,topic,facet LIMIT 1""",
        {"owner": owner, "focus": focus, "include_transports": include_transports, "topic": topic}).fetchone()


def featured_contrast(points, sources, *, facet=None):
    """One attributable contrast, compatible with both a graph pair and an inbox snapshot."""
    order = {s["id"]: i for i, s in enumerate(sources)}
    candidates = []
    for point in points:
        if (point["topic"] == "Client updates" or len(point["choices"]) < 2
                or (facet and point["facet"] != facet)):
            continue
        def rank(citation):
            return -context_rank(citation["quote"]), order[citation["source_id"]]

        sides = []
        for choice in point["choices"]:
            citation = min(choice["evidence"], key=rank)
            sides.append({**citation, "value": choice["value"]})
        sides = sorted(sides, key=rank)[:2]
        candidates.append((({"Role": 0, "Workload": 1}.get(point["facet"], 2),
                            sum(rank(s)[0] for s in sides), point["facet"]), sides, point))
    if not candidates:
        return None
    _, sides, point = min(candidates, key=lambda entry: entry[0])
    sides.sort(key=lambda s: order[s["source_id"]])
    # Add at most two other differences for this same pair. A popular third
    # reading must never fill an empty cell or lend a reason to one side.
    ids = [s["source_id"] for s in sides]
    details = []
    for other in points:
        if other["topic"] != point["topic"] or other["facet"] == point["facet"] or len(other["choices"]) < 2:
            continue
        by_id = {e["source_id"]: {**e, "value": group["value"]}
                 for group in other["choices"] for e in group["evidence"] if e["source_id"] in ids}
        if len({item["value"] for item in by_id.values()}) == 2:
            details.append({"facet": other["facet"], "sides": [by_id[sid] for sid in ids]})
            if len(details) == 2:
                break
    return {"topic": point["topic"], "facet": point["facet"], "details": details, "sides": [
        {**side, **split_context(side["quote"]), "source": sources[order[side["source_id"]]]}
        for side in sides
    ]}
