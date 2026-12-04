from datetime import timedelta

from fsrs import Card, Scheduler, State

scheduler = Scheduler(desired_retention=0.95, enable_fuzzing=False)
POLICY = "adaptive-graph-v3"
AUTOMATIC_KINDS = {"shared_technology", "related_to"}
TRANSFER_DELAY = timedelta(days=1)


def retention(db, owner):
    summary = db.execute("""SELECT count(*) AS reviews,
        count(*) FILTER (WHERE rating <> 'Again' AND NOT missed) AS recalled,
        avg(predicted_recall) AS mean_prediction,
        coalesce(sum((point_results->>'total')::integer),0) AS points,
        coalesce(sum((point_results->>'correct')::integer),0) AS recalled_points
        FROM attempts WHERE owner=%s AND revealed_at >= now() - interval '30 days'
        AND predicted_recall IS NOT NULL""", (owner,)).fetchone()
    return {**summary, "target": scheduler.desired_retention}

# This is the same set of items for the due count, next date, and saved queue.
# Discovered edges first become eligible one day after both concepts have been recalled.
ELIGIBLE = """
    WITH eligible AS MATERIALIZED (
        SELECT id,due_at,CASE WHEN revision=0 THEN 'new'
            WHEN state->>'state' IN ('1','3') THEN 'followup' ELSE 'review' END AS bucket FROM items
        WHERE owner=%s AND source_id IS NOT NULL
        UNION ALL
        SELECT i.id,
            CASE WHEN c.kind IN ('shared_technology','related_to')
                 THEN greatest(i.due_at,greatest(l.reviewed_at,r.reviewed_at)+%s)
                 ELSE i.due_at END,
            CASE WHEN c.kind IN ('shared_technology','related_to') THEN 'automatic' ELSE 'manual' END
        FROM connections c JOIN items i ON (i.owner,i.connection_id)=(c.owner,c.id)
        LEFT JOIN LATERAL (
            SELECT reviewed_at FROM attempts a WHERE (a.owner,a.item_id)=(c.owner,c.left_id)
            AND a.rating IN ('Good','Easy') ORDER BY reviewed_at LIMIT 1
        ) l ON true
        LEFT JOIN LATERAL (
            SELECT reviewed_at FROM attempts a WHERE (a.owner,a.item_id)=(c.owner,c.right_id)
            AND a.rating IN ('Good','Easy') ORDER BY reviewed_at LIMIT 1
        ) r ON true
        WHERE c.owner=%s AND c.decision='approved'
        AND (c.kind NOT IN ('shared_technology','related_to')
             OR (l.reviewed_at IS NOT NULL AND r.reviewed_at IS NOT NULL))
    )
"""

CANDIDATES = """
    SELECT i.id,i.state,i.revision,picked.due_at,i.connection_id,c.kind,
        coalesce(s.title,ls.title || ' / ' || rs.title) AS title,
        last.rating,last.scenario_index,c.left_id,c.right_id,
        last.rating='Again' AND EXISTS (
            SELECT 1 FROM attempts a WHERE (a.owner,a.item_id)=(c.owner,c.left_id)
            AND a.rating IN ('Good','Easy')
        ) AND EXISTS (
            SELECT 1 FROM attempts a WHERE (a.owner,a.item_id)=(c.owner,c.right_id)
            AND a.rating IN ('Good','Easy')
        ) AS missed_connection
    FROM (VALUES ('new'),('followup'),('review'),('automatic'),('manual')) AS b(bucket)
    CROSS JOIN LATERAL (
        SELECT id,due_at FROM eligible WHERE bucket=b.bucket AND due_at<=now()
        ORDER BY due_at,id LIMIT %s
    ) picked
    JOIN items i ON i.owner=%s AND i.id=picked.id
    LEFT JOIN sources s ON (i.owner,i.source_id)=(s.owner,s.id)
    LEFT JOIN connections c ON (i.owner,i.connection_id)=(c.owner,c.id)
    LEFT JOIN items l ON (l.owner,l.id)=(c.owner,c.left_id)
    LEFT JOIN items r ON (r.owner,r.id)=(c.owner,c.right_id)
    LEFT JOIN sources ls ON (ls.owner,ls.id)=(l.owner,l.source_id)
    LEFT JOIN sources rs ON (rs.owner,rs.id)=(r.owner,r.source_id)
    LEFT JOIN LATERAL (
        SELECT rating,scenario_index FROM attempts a
        WHERE c.id IS NOT NULL AND (a.owner,a.item_id)=(i.owner,i.id)
        ORDER BY reviewed_at DESC,key DESC LIMIT 1
    ) last ON true
"""


def protected(row, now):
    return not row["connection_id"] and (
        row["due_at"] <= now - timedelta(days=1) or short_follow_up(row))


def short_follow_up(row):
    return row["revision"] and row["state"]["state"] in (State.Learning, State.Relearning)


def priority(row, now):
    risk = 1.0
    if row["connection_id"]:
        tier = 3
    elif not row["revision"]:
        tier = 2 if protected(row, now) else 3
    elif short_follow_up(row):
        tier = 0
    else:
        tier = 1
        risk = scheduler.get_card_retrievability(Card.from_dict(row["state"]), now)
    return tier, risk, row["due_at"], row["id"]


def plan_queue(db, owner, budget):
    planned = db.execute(ELIGIBLE + ", candidates AS (" + CANDIDATES + """), summary AS (
        SELECT now() AS instant,COUNT(*) FILTER (WHERE due_at<=now()) AS due_count,
            MIN(due_at) FILTER (WHERE due_at>now()) AS next_due FROM eligible
        )
        SELECT summary.*,candidates.* FROM summary LEFT JOIN candidates ON true
        """, (owner, TRANSFER_DELAY, owner, max(4 * budget, 60), owner)).fetchall()
    now = planned[0]["instant"]
    candidates = [row for row in planned if row["id"] is not None]

    baseline = sorted((row for row in candidates if row["kind"] not in AUTOMATIC_KINDS),
                      key=lambda row: priority(row, now))[:budget]
    protected_count = sum(protected(row, now) for row in baseline)
    free = budget - len(baseline)
    slots = min(budget - protected_count, max(free, budget // 5))
    baseline_ids = {row["id"] for row in baseline}
    graph = pick_connections(candidates, baseline_ids, slots)

    remaining = len(baseline) + len(graph) - budget
    retained = []
    for row in reversed(baseline):
        if remaining > 0 and not protected(row, now):
            remaining -= 1
        else:
            retained.append(row)
    rows = list(reversed(retained))
    for index, row in enumerate(graph):
        # Keep a recall between graph prompts where possible and avoid cueing an
        # endpoint by placing its graph question directly before it.
        place = min(len(rows), max(1, (index + 1) * len(retained) // (len(graph) + 1) + index))
        while place < len(rows) and rows[place]["id"] in (row["left_id"], row["right_id"]):
            place += 1
        rows.insert(place, row)

    return {"due_count": planned[0]["due_count"], "next_due": planned[0]["next_due"],
            "policy": POLICY, "displaced_due": len(baseline_ids - {row["id"] for row in rows}),
            "items": [describe(row, now) for row in rows]}


def pick_connections(candidates, baseline_ids, slots):
    ranked = sorted((row for row in candidates if row["id"] not in baseline_ids
                     and (row["kind"] in AUTOMATIC_KINDS or row["missed_connection"])),
                    key=lambda row: (not row["missed_connection"], row["due_at"], row["id"]))
    selected = []
    covered = set()
    for row in ranked:
        if len(selected) == slots:
            break
        endpoints = {row["left_id"], row["right_id"]}
        if covered.isdisjoint(endpoints):
            selected.append(row)
            covered.update(endpoints)
    return selected


def describe(row, now):
    kind = row["kind"]
    mode, scenario = ("connect" if row["connection_id"] else "recall"), None
    if kind == "shared_technology":
        last = row["scenario_index"]
        mode = "apply"
        scenario = 0 if last is None else last if row["rating"] in ("Again", "Hard") else 1 - last
    elif kind == "contrasts_with" and row["revision"]:
        mode, scenario = "apply", (row["revision"] - 1) % 2

    if row["missed_connection"]:
        reason = "Previously missed connection"
    elif kind == "shared_technology":
        reason = "Same technology in two contexts"
    elif kind == "related_to":
        reason = "Compare related concepts"
    elif row["connection_id"]:
        reason = "Scheduled connection" if row["revision"] else "First connection practice"
    elif short_follow_up(row):
        reason = "Short follow-up after practice"
    elif protected(row, now):
        reason = "Overdue recall"
    elif not row["revision"]:
        reason = "First recall"
    else:
        reason = "Spaced review due"

    return {**{key: row[key] for key in ("id", "title", "revision", "due_at")},
            "mode": mode, "scenario": scenario, "reason": reason}
