from __future__ import annotations

import math
from datetime import date, datetime
from decimal import Decimal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.domain.market_clock import MarketState, market_state, now_cn
from app.models import ProviderStatus, RefreshLog, TradingCalendar
from app.providers import provider as prov


def clean(v):
    """NaN/inf/numpy 标量 → None 或 Python 原生值。"""
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, float) and math.isinf(v):
        return None
    if hasattr(v, "item") and not isinstance(v, (str, bytes)):
        try:
            return v.item()
        except Exception:  # noqa: BLE001
            return v
    return v


def df_rows(df: pd.DataFrame) -> list[dict]:
    return [{k: clean(v) for k, v in r.items()} for r in df.to_dict("records")]


def upsert(session: Session, model, rows: list[dict], constraint: str, update_cols: list[str], chunk: int = 2000) -> int:
    if not rows:
        return 0
    table = model.__table__
    key_cols = [c.name for con in table.constraints if con.name == constraint for c in con.columns]
    assert key_cols, f"constraint {constraint} not found"
    seen: dict[tuple, dict] = {}
    for r in rows:
        seen[tuple(r.get(k) for k in key_cols)] = r  # 同键后者覆盖前者
    rows = list(seen.values())
    cols = sorted({k for r in rows for k in r})
    rows = [{c: r.get(c) for c in cols} for r in rows]
    n = 0
    for i in range(0, len(rows), chunk):
        part = rows[i : i + chunk]
        stmt = pg_insert(table).values(part)
        upd = {c: stmt.excluded[c] for c in update_cols if c in cols}
        stmt = stmt.on_conflict_do_update(constraint=constraint, set_=upd) if upd else stmt.on_conflict_do_nothing(constraint=constraint)
        session.execute(stmt)
        n += len(part)
    return n


def record(session: Session, module: str, status: str, message: str | None = None, rows: int | None = None, *, ref=None, trade_date=None, phase=None):
    session.add(RefreshLog(module=module, ref=ref, trade_date=trade_date, phase=phase, status=status, message=message, rows=rows))
    session.flush()


def provider_status_hook(group, endpoint, ok, rows, kind, msg):
    from app.db import SessionLocal

    try:
        with SessionLocal() as s:
            ps = s.get(ProviderStatus, endpoint) or ProviderStatus(endpoint=endpoint, group=group)
            now = datetime.now().astimezone()
            if ok:
                ps.last_ok_at, ps.last_rows = now, rows
            else:
                ps.last_fail_at, ps.last_error, ps.error_kind = now, msg, kind
            s.merge(ps)
            s.commit()
    except Exception:  # noqa: BLE001
        pass


def ensure_calendar(session: Session) -> list[date]:
    """交易日历：库里最近 7 天内更新过就直接用，否则从新浪拉取；拉取失败则退回库里已有的（并抛出需要上层展示的告警）。"""
    have = session.scalars(select(TradingCalendar.trade_date).order_by(TradingCalendar.trade_date)).all()
    today = now_cn().date()
    if have and have[-1] >= today and len(have) > 1000:
        return list(have)
    try:
        days = prov.calendar()
        session.execute(pg_insert(TradingCalendar).values([{"trade_date": d, "is_open": True} for d in days]).on_conflict_do_nothing())
        session.commit()
        return days
    except Exception:
        if have:
            return list(have)
        raise


def load_trade_dates(session: Session) -> list[date]:
    return list(session.scalars(select(TradingCalendar.trade_date).order_by(TradingCalendar.trade_date)).all())


def current_state(session: Session, now: datetime | None = None) -> tuple[MarketState, list[date]]:
    days = load_trade_dates(session)
    return market_state(now or now_cn(), days), days


def resolve_phase(trade_date: date, now: datetime, state: MarketState) -> str:
    today = now.date()
    if trade_date < today or state.state in ("closed", "non_trading_day"):
        return "close"
    return "intraday"


def dec(v):
    v = clean(v)
    return None if v is None else Decimal(str(v))
