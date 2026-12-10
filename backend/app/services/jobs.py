"""刷新任务队列：refresh_jobs 表 + worker 线程。全量刷新按阶段并行。"""

from __future__ import annotations

import logging
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, text

from app.db import SessionLocal
from app.models import RefreshJob, RefreshLog
from app.services import ingest
from app.services.common import record

log = logging.getLogger("jobs")

STAGES = [
    ["market", "limit_pools", "sectors", "etf"],
    ["etf_shares", "etf_history", "history"],
    ["emotion", "etf_analytics"],
]
MODULE_LABELS = {
    "market": "市场行情", "limit_pools": "涨跌停池", "sectors": "板块与资金流", "etf": "ETF 行情/净值", "etf_shares": "ETF 份额", "etf_history": "ETF 历史日线",
    "history": "板块/涨停池历史与情绪回算", "emotion": "情绪评分", "etf_analytics": "ETF 变化估算", "stock_flow": "个股资金流(同花顺)",
}
ALL_MODULES = list(ingest.MODULES)


def now():
    return datetime.now(timezone.utc)


def enqueue(module: str, params: dict | None = None) -> RefreshJob:
    with SessionLocal() as s:
        ex = s.scalar(select(RefreshJob).where(RefreshJob.module == module, RefreshJob.status.in_(["pending", "running"])).order_by(RefreshJob.id.desc()))
        if ex:
            return ex
        j = RefreshJob(module=module, params=params or {}, status="pending", progress=0)
        s.add(j)
        s.commit()
        s.refresh(j)
        return j


def claim_next() -> int | None:
    with SessionLocal() as s:
        r = s.execute(text("""UPDATE refresh_jobs SET status='running', started_at=now() WHERE id = (
            SELECT id FROM refresh_jobs WHERE status='pending' ORDER BY id FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING id""")).first()
        s.commit()
        return r[0] if r else None


def recover_interrupted() -> int:
    with SessionLocal() as s:
        r = s.execute(text("UPDATE refresh_jobs SET status='failed', finished_at=now(), error='worker 重启，任务被中断' WHERE status='running'"))
        s.commit()
        return r.rowcount or 0


def _run_module(name: str, params: dict) -> dict:
    t0 = datetime.now()
    try:
        with SessionLocal() as s:
            ctx = ingest.make_ctx(s, params)
        res = ingest.MODULES[name](ctx)
        return {"module": name, "label": MODULE_LABELS[name], "status": res.status, "message": res.message, "rows": res.rows, "notes": res.notes,
                "seconds": round((datetime.now() - t0).total_seconds(), 1)}
    except Exception as e:  # noqa: BLE001
        log.error("module %s failed: %s\n%s", name, e, traceback.format_exc())
        try:
            with SessionLocal() as s:
                record(s, name, "error", str(e)[:500])
                s.commit()
        except Exception:  # noqa: BLE001
            pass
        return {"module": name, "label": MODULE_LABELS[name], "status": "error", "message": str(e)[:500], "rows": 0, "notes": [], "seconds": round((datetime.now() - t0).total_seconds(), 1)}


def run_job(job_id: int) -> None:
    with SessionLocal() as s:
        j = s.get(RefreshJob, job_id)
        module, params = j.module, dict(j.params or {})
    stages = [[m for m in st] for st in STAGES]
    if module == "global":
        if params.get("stock_flow"):
            stages[1].append("stock_flow")
    else:
        stages = [[module]]
    total = sum(len(x) for x in stages)
    results: list[dict] = []
    for stage in stages:
        with ThreadPoolExecutor(len(stage)) as ex:
            futs = [ex.submit(_run_module, m, params) for m in stage]
            for f in futs:
                results.append(f.result())
                with SessionLocal() as s:
                    j = s.get(RefreshJob, job_id)
                    j.progress = int(len(results) / total * 100)
                    j.result = {"modules": results}
                    s.commit()
    failed = [r for r in results if r["status"] == "error"]
    with SessionLocal() as s:
        j = s.get(RefreshJob, job_id)
        j.status = "failed" if len(failed) == len(results) else "done"
        j.progress = 100
        j.result = {"modules": results, "failed": len(failed), "partial": len([r for r in results if r["status"] == "partial"])}
        j.finished_at = now()
        s.commit()


def prune_old_jobs(days: int = 7) -> None:
    with SessionLocal() as s:
        s.execute(delete(RefreshJob).where(RefreshJob.created_at < now() - timedelta(days=days)))
        s.execute(delete(RefreshLog).where(RefreshLog.created_at < now() - timedelta(days=60)))
        s.commit()
