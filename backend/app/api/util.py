from __future__ import annotations

import math
from datetime import date, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.domain.market_clock import now_cn
from app.services.common import current_state


def safe(o):
    """递归把 Decimal/NaN/日期转成 JSON 友好的值（NaN → None）。"""
    if isinstance(o, dict):
        return {str(k): safe(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [safe(v) for v in o]
    if isinstance(o, Decimal):
        return float(o)
    if isinstance(o, float):
        return None if math.isnan(o) or math.isinf(o) else o
    if isinstance(o, (datetime, date)):
        return o.isoformat()
    if hasattr(o, "item") and not isinstance(o, (str, bytes)):
        try:
            return safe(o.item())
        except Exception:  # noqa: BLE001
            return str(o)
    return o


def resolve_date(session: Session, q: str | None):
    state, days = current_state(session)
    if not days:
        raise HTTPException(503, "交易日历为空，请先在页面顶部点击「刷新全部数据」")
    if q:
        try:
            d = date.fromisoformat(q)
        except ValueError:
            raise HTTPException(400, "日期格式应为 YYYY-MM-DD")
        if d not in set(days) or d > now_cn().date():
            raise HTTPException(400, f"{q} 不是已发生的交易日")
        return d, state, days
    d = state.last_trade_date
    if state.today_is_trading_day and state.state != "pre_open":
        d = now_cn().date()
    return d, state, days


def market_block(state, d: date, phase: str | None):
    return {"state": state.state, "label": state.label, "today_is_trading_day": state.today_is_trading_day, "last_trade_date": state.last_trade_date,
            "explanation": state.explanation, "trade_date": d, "phase": phase,
            "phase_label": {"intraday": "盘中数据", "close": "收盘数据"}.get(phase or "", "无数据")}


def src(*rows):
    out = []
    for name, r in rows:
        if r is None:
            out.append({"name": name, "source": None, "as_of": None, "fetched_at": None})
        else:
            out.append({"name": name, "source": getattr(r, "source", None), "as_of": getattr(r, "as_of", None), "fetched_at": getattr(r, "fetched_at", None)})
    return out
