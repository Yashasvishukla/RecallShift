import hashlib
import os

FSRS_POLICY = "fsrs-v1"
GRAPH_POLICY = "graph-v1"

ELIGIBLE = "i.owner=%s AND (i.connection_id IS NULL OR c.decision='approved')"
ITEMS = """FROM items i
    LEFT JOIN sources s ON (i.owner,i.source_id)=(s.owner,s.id)
    LEFT JOIN connections c ON (i.owner,i.connection_id)=(c.owner,c.id)"""
TITLE = """coalesce(s.title, (
    SELECT a.title || ' / ' || b.title FROM items l
    JOIN sources a ON (l.owner,l.source_id)=(a.owner,a.id)
    JOIN items r ON (r.owner,r.id)=(c.owner,c.right_id)
    JOIN sources b ON (r.owner,r.source_id)=(b.owner,b.id)
    WHERE (l.owner,l.id)=(c.owner,c.left_id)))"""
FIELDS = f"""i.id,i.revision,i.due_at,i.connection_id,c.kind,{TITLE} AS title,
    i.connection_id IS NULL AND i.due_at<=now()-interval '1 day' AS protected"""


def policy_for(owner):
    enabled = os.getenv("GRAPH_PRIORITY_EXPERIMENT", "").lower() == "true"
    if not enabled:
        return FSRS_POLICY
    cohort = hashlib.sha256(b"recallshift:graph-v1:" + owner.bytes).digest()[0]
    return GRAPH_POLICY if cohort < 128 else FSRS_POLICY


def summary(db, owner):
    return db.execute(f"""SELECT COUNT(*) FILTER (WHERE i.due_at<=now()) AS due_count,
        MIN(i.due_at) FILTER (WHERE i.due_at>now()) AS next_due
        {ITEMS} WHERE {ELIGIBLE}""", (owner,)).fetchone()


def plan_queue(db, owner, budget):
    policy = policy_for(owner)
    baseline = db.execute(f"""SELECT {FIELDS} {ITEMS} WHERE {ELIGIBLE} AND i.due_at<=now()
        ORDER BY i.due_at,i.id LIMIT %s""", (owner, budget)).fetchall()
    protected = [row for row in baseline if row["protected"]]
    slots = min(budget // 5, budget - len(protected))
    promoted = []
    if policy == GRAPH_POLICY and slots:
        promoted = db.execute(f"""SELECT {FIELDS} {ITEMS} WHERE i.owner=%s AND c.decision='approved'
            AND i.due_at<=now()
            AND (SELECT rating FROM attempts a WHERE (a.owner,a.item_id)=(i.owner,i.id)
                 ORDER BY a.reviewed_at DESC LIMIT 1)='Again'
            AND EXISTS (SELECT 1 FROM attempts a WHERE (a.owner,a.item_id)=(c.owner,c.left_id)
                        AND a.rating IN ('Good','Easy'))
            AND EXISTS (SELECT 1 FROM attempts a WHERE (a.owner,a.item_id)=(c.owner,c.right_id)
                        AND a.rating IN ('Good','Easy'))
            ORDER BY i.due_at,i.id LIMIT %s""", (owner, slots)).fetchall()
    promoted_ids = {row["id"] for row in promoted}
    rows = baseline
    if promoted:
        rows = (protected + promoted + [
            row for row in baseline if not row["protected"] and row["id"] not in promoted_ids
        ])[:budget]
    displaced = len({row["id"] for row in baseline} - {row["id"] for row in rows})
    items = []
    for row in rows:
        mode = "connect" if row["connection_id"] else "recall"
        scenario = None
        if row["kind"] == "contrasts_with" and row["revision"]:
            mode, scenario = "apply", (row["revision"] - 1) % 2
        reason = ("Previously missed connection after successful concept reviews"
                  if row["id"] in promoted_ids else
                  "Scheduled review" if row["revision"] else f"First {mode} practice after approval")
        items.append({**{key: row[key] for key in ("id", "title", "revision", "due_at")},
                      "mode": mode, "scenario": scenario, "reason": reason})
    return policy, displaced, items
