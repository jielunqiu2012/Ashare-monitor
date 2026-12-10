from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.api.util import safe
from app.db import SessionLocal
from app.models import ProviderStatus, RefreshJob, RefreshLog
from app.services import jobs
from app.services.common import current_state

router = APIRouter(prefix="/refresh")
VALID = {"global", *jobs.ALL_MODULES}


class RefreshIn(BaseModel):
    module: str = "global"
    stock_flow: bool = False


def _job(j: RefreshJob):
    return {"id": j.id, "module": j.module, "label": "全部数据" if j.module == "global" else jobs.MODULE_LABELS.get(j.module, j.module), "status": j.status, "progress": j.progress,
            "result": j.result, "error": j.error, "created_at": j.created_at, "started_at": j.started_at, "finished_at": j.finished_at}


@router.post("")
def start(b: RefreshIn):
    if b.module not in VALID:
        raise HTTPException(400, f"未知模块 {b.module}")
    j = jobs.enqueue(b.module, {"stock_flow": b.stock_flow})
    return safe(_job(j))


@router.get("/latest")
def latest(module: str | None = None):
    with SessionLocal() as s:
        q = select(RefreshJob).order_by(RefreshJob.id.desc())
        if module:
            q = q.where(RefreshJob.module == module)
        j = s.scalar(q.limit(1))
        return safe({"job": _job(j) if j else None})


@router.get("/status")
def status():
    with SessionLocal() as s:
        st, _ = current_state(s)
        provs = s.scalars(select(ProviderStatus).order_by(ProviderStatus.group, ProviderStatus.endpoint)).all()
        logs = s.scalars(select(RefreshLog).order_by(RefreshLog.id.desc()).limit(60)).all()
        js = s.scalars(select(RefreshJob).order_by(RefreshJob.id.desc()).limit(8)).all()
        return safe({"market_state": {"label": st.label, "explanation": st.explanation},
                     "providers": [{"endpoint": p.endpoint, "group": p.group, "last_ok_at": p.last_ok_at, "last_fail_at": p.last_fail_at, "last_error": p.last_error, "error_kind": p.error_kind, "last_rows": p.last_rows} for p in provs],
                     "logs": [{"module": r.module, "ref": r.ref, "trade_date": r.trade_date, "phase": r.phase, "status": r.status, "message": r.message, "rows": r.rows, "created_at": r.created_at} for r in logs],
                     "jobs": [_job(j) for j in js]})


@router.get("/{job_id}")
def get_job(job_id: int):
    with SessionLocal() as s:
        j = s.get(RefreshJob, job_id)
        if not j:
            raise HTTPException(404, "任务不存在")
        return safe(_job(j))
