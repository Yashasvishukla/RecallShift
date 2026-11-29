import json
import logging

import psycopg
from fastapi import APIRouter, Response

from .auth import connect

router = APIRouter(prefix="/health", include_in_schema=False)
request_logger = logging.getLogger("uvicorn.error.recallshift")


def emit(logger, event, **fields):
    logger.info("%s", json.dumps({"event": event, **fields}, separators=(",", ":")))


@router.get("/live")
def live():
    return {"status": "ok"}


@router.get("/ready")
def ready(response: Response):
    try:
        with connect(timeout=2) as db:
            db.execute("SET LOCAL statement_timeout='1s'")
            db.execute("SELECT 1 FROM import_jobs LIMIT 0")
    except (KeyError, psycopg.Error):
        response.status_code = 503
        return {"status": "unavailable"}
    return {"status": "ok"}
