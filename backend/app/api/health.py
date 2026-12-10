from datetime import datetime, timezone

from fastapi import APIRouter
from sqlalchemy import text

from app.db import SessionLocal
from app.models import Heartbeat

router = APIRouter()


@router.get("/health")
def health():
    with SessionLocal() as s:
        s.execute(text("select 1"))
        hb = s.get(Heartbeat, "worker")
    age = (datetime.now(timezone.utc) - hb.beat_at).total_seconds() if hb else None
    return {"status": "ok", "db": "ok", "worker_heartbeat_age_seconds": age, "worker": "ok" if age is not None and age < 60 else "unknown"}
