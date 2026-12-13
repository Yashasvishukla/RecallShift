import hashlib
import hmac
import os
import secrets
from datetime import time
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.rows import dict_row
from pydantic import BaseModel, Field, StringConstraints

from .provider_settings import Provider, formatter_settings

router = APIRouter()
COOKIE = "recallshift_session"


def connect():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row, options="-c timezone=UTC")


def connection():
    with connect() as conn:
        yield conn


DB = Annotated[psycopg.Connection, Depends(connection, scope="function")]


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt),
                          n=2**15, r=8, p=1, maxmem=64 * 1024**2).hex()


def encode_password(value):
    salt = secrets.token_hex(16)
    return salt + "." + password_hash(value, salt)


class Credentials(BaseModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True,
                                               pattern=r"^[A-Za-z0-9_.-]{3,64}$")]
    password: str = Field(min_length=12, max_length=256)


class Recovery(Credentials):
    recovery_code: str = Field(min_length=20, max_length=128)


def owner(request: Request, db: DB):
    row = db.execute("SELECT owner FROM logins WHERE digest=%s AND expires > now()",
                     (digest(request.cookies.get(COOKIE, "")),)).fetchone()
    if not row:
        raise HTTPException(401, "Sign in to continue.")
    user = row["owner"]
    expected = request.headers.get("x-expected-owner")
    if expected and expected != str(user):
        raise HTTPException(401, "Your account changed. Sign in again.")
    db.execute("SELECT set_config('app.owner',%s,true)", (str(user),))
    return user


User = Annotated[UUID, Depends(owner)]


def issue_login(user, db, response):
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO logins(digest,owner) VALUES (%s,%s)", (digest(token), user))
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", path="/",
                        secure=os.getenv("COOKIE_SECURE", "true").lower() == "true",
                        max_age=7 * 86400)


@router.post("/auth/register", status_code=201)
def register(data: Credentials, db: DB, response: Response):
    code = secrets.token_urlsafe(24)
    row = db.execute("""INSERT INTO learners(username,password_hash,recovery_hash)
        VALUES (%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
        (data.username, encode_password(data.password), digest(code))).fetchone()
    if not row:
        raise HTTPException(409, "Choose another username or sign in.")
    issue_login(row["id"], db, response)
    return {"recovery_code": code}


@router.post("/auth/login")
def login(data: Credentials, db: DB, response: Response):
    row = db.execute("SELECT id,password_hash FROM learners WHERE username=%s FOR SHARE",
                     (data.username,)).fetchone()
    salt, expected = row["password_hash"].split(".") if row else ("00"*16, "")
    if not hmac.compare_digest(password_hash(data.password, salt), expected):
        raise HTTPException(401, "Check your username and password.")
    issue_login(row["id"], db, response)
    return {"ok": True}


@router.post("/auth/recover")
def recover(data: Recovery, db: DB, response: Response):
    code = secrets.token_urlsafe(24)
    row = db.execute("""UPDATE learners SET password_hash=%s,recovery_hash=%s
        WHERE username=%s AND recovery_hash=%s RETURNING id""",
        (encode_password(data.password), digest(code), data.username, digest(data.recovery_code))).fetchone()
    if not row:
        raise HTTPException(401, "Check your username and recovery code.")
    db.execute("DELETE FROM logins WHERE owner=%s", (row["id"],))
    issue_login(row["id"], db, response)
    return {"recovery_code": code}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: DB):
    db.execute("DELETE FROM logins WHERE digest=%s", (digest(request.cookies.get(COOKIE, "")),))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


class Preferences(BaseModel):
    budget: int = Field(ge=1, le=60)
    timezone: str = Field(min_length=1, max_length=100)
    ai_processing: bool | None = None
    brief_provider: Provider | None = None
    review_time: time | None = None


@router.get("/me")
def me(user: User, db: DB):
    row = db.execute("""SELECT id,username,budget,timezone,ai_processing,review_time,brief_provider
        FROM learners WHERE id=%s""", (user,)).fetchone()
    config = formatter_settings()
    return {**row, "formatter_provider": config.provider, "formatter_name": config.name,
            "formatter_model": config.model}


@router.put("/me")
def preferences(data: Preferences, user: User, db: DB):
    try:
        ZoneInfo(data.timezone)
    except (ValueError, ZoneInfoNotFoundError):
        raise HTTPException(422, "Choose a valid IANA time zone.")
    if data.review_time and (data.review_time.tzinfo or data.review_time.second or data.review_time.microsecond):
        raise HTTPException(422, "Choose a local review time to the minute.")
    old = db.execute("SELECT ai_processing,brief_provider FROM learners WHERE id=%s FOR NO KEY UPDATE",
                     (user,)).fetchone()
    enabled = old["ai_processing"] if data.ai_processing is None else data.ai_processing
    provider = (data.brief_provider or old["brief_provider"] or "xai") if enabled else None
    db.execute("""UPDATE learners SET budget=%s,timezone=%s,
        review_time=coalesce(%s,review_time),
        ai_processing=%s,brief_provider=%s,
        ai_consent_version=ai_consent_version+CASE WHEN ai_processing<>%s OR brief_provider IS DISTINCT FROM %s THEN 1 ELSE 0 END
        WHERE id=%s""", (data.budget, data.timezone, data.review_time, enabled, provider, enabled, provider, user))
    return me(user, db)
