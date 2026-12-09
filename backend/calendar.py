from datetime import date, datetime, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .auth import DB, User

router = APIRouter()
DURATION_MINUTES = 15
REVIEW_INTERVALS = (1, 3, 7, 14, 30)


def lock_schedule(db, owner):
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (f"reading-calendar:{owner}",))


def scheduled_slot(db, owner, source, days=0):
    row = db.execute("""SELECT next_reading_slot(id,(now() AT TIME ZONE timezone)::date+%s,%s) AS due_at
        FROM learners WHERE id=%s""", (days, source, owner)).fetchone()
    return row["due_at"]


def ensure_slot(db, owner, source):
    if db.execute("SELECT 1 FROM source_reviews WHERE owner=%s AND source_id=%s", (owner, source)).fetchone():
        return
    lock_schedule(db, owner)
    due = scheduled_slot(db, owner, source)
    if due is None:
        return
    db.execute("""INSERT INTO source_reviews(owner,source_id,review_count,due_at) VALUES (%s,%s,0,%s)
        ON CONFLICT (owner,source_id) DO NOTHING""", (owner, source, due))


def local_instant(local, zone):
    # A nonexistent DST wall time must not silently move to a different calendar slot.
    for fold in (0, 1):
        candidate = local.replace(tzinfo=zone, fold=fold)
        utc = candidate.astimezone(timezone.utc)
        if utc.astimezone(zone).replace(tzinfo=None) == local:
            return utc
    raise HTTPException(422, "That local time is skipped by a clock change. Choose another time.")


@router.get("/reading/calendar")
def calendar(user: User, db: DB, start: date):
    if not 1901 <= start.year <= 9997:
        raise HTTPException(422, "Choose a valid week.")
    end = start + timedelta(days=7)
    domain = db.execute("""SELECT timezone FROM learners WHERE id=%s""", (user,)).fetchone()
    # Group by the learner's local dates, including both occurrences of a repeated hour.
    rows = db.execute("""SELECT s.id,s.title,s.kind,r.due_at AS starts_at,
            to_char(r.due_at AT TIME ZONE l.timezone,'YYYY-MM-DD"T"HH24:MI') AS starts_local,r.version,
            r.due_at<now() AS overdue
        FROM source_reviews r JOIN sources s ON (s.owner,s.id)=(r.owner,r.source_id)
        JOIN learners l ON l.id=r.owner
        WHERE r.owner=%s AND r.due_at>=(%s::date::timestamp AT TIME ZONE l.timezone)
            AND r.due_at<(%s::date::timestamp AT TIME ZONE l.timezone)
        ORDER BY r.due_at,s.id""", (user, start, end)).fetchall()
    overdue = db.execute("""SELECT s.id,s.title,s.kind,r.due_at AS starts_at,
            to_char(r.due_at AT TIME ZONE l.timezone,'YYYY-MM-DD"T"HH24:MI') AS starts_local,r.version,true AS overdue
        FROM source_reviews r JOIN sources s ON (s.owner,s.id)=(r.owner,r.source_id)
        JOIN learners l ON l.id=r.owner
        WHERE r.owner=%s AND r.due_at<now() AND r.due_at<(%s::date::timestamp AT TIME ZONE l.timezone)
        ORDER BY r.due_at DESC,s.id LIMIT 50""", (user, start)).fetchall()
    return {"items": rows, "earlier_overdue": overdue, "timezone": domain["timezone"], "duration_minutes": DURATION_MINUTES}


class Move(BaseModel):
    starts_local: str = Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d$")
    version: int = Field(ge=1)


@router.patch("/reading/calendar/{id}")
def move(id: UUID, data: Move, user: User, db: DB):
    lock_schedule(db, user)
    settings = db.execute("SELECT timezone FROM learners WHERE id=%s", (user,)).fetchone()
    try:
        local = datetime.fromisoformat(data.starts_local)
        if not 1901 <= local.year <= 9997:
            raise ValueError
    except ValueError:
        raise HTTPException(422, "Choose a valid date and time.") from None
    starts_at = local_instant(local, ZoneInfo(settings["timezone"]))
    existing = db.execute("""SELECT due_at,version FROM source_reviews
        WHERE owner=%s AND source_id=%s""", (user, id)).fetchone()
    if not existing:
        raise HTTPException(404, "This review could not be found.")
    if existing["due_at"] == starts_at and existing["version"] in (data.version, data.version + 1):
        return {"starts_at": starts_at, "version": existing["version"]}
    if existing["version"] != data.version:
        raise HTTPException(409, "This review changed. Reload the calendar and try again.")
    result = db.execute("""UPDATE source_reviews SET due_at=%s,version=version+1
        WHERE owner=%s AND source_id=%s RETURNING version""", (starts_at, user, id)).fetchone()
    return {"starts_at": starts_at, "version": result["version"]}
