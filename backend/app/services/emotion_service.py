"""从数据库汇总情绪评分输入并计算。可用性判断：涨跌停池「已成功抓取」才算可用，空池=0，没抓过=缺失。"""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.market_clock import previous_trade_date
from app.indicators import emotion as em
from app.indicators.liquidity import same_time_compare
from app.models import EmotionDaily, LimitUpDaily, MarketDaily, MarketSnapshot, RefreshLog
from app.services import sector_service as sec
from app.services.common import load_trade_dates


def pool_state(session: Session, d: date, pool: str) -> tuple[bool, list[LimitUpDaily]]:
    """(是否成功抓取过, 记录)。"""
    ok = session.scalar(select(func.count()).select_from(RefreshLog).where(
        RefreshLog.module == "limit_pools", RefreshLog.ref == pool, RefreshLog.trade_date == d, RefreshLog.status == "ok")) > 0
    rows = session.scalars(select(LimitUpDaily).where(LimitUpDaily.trade_date == d, LimitUpDaily.pool_type == pool).order_by(LimitUpDaily.phase.desc())).all() if ok else []
    if rows:  # 同一天可能有 close 与 intraday：优先 close
        best = "close" if any(r.phase == "close" for r in rows) else rows[0].phase
        rows = [r for r in rows if r.phase == best]
    return ok, rows


def _bars(session: Session, d: date) -> dict[int, float]:
    rows = session.execute(select(MarketSnapshot.minute_of_day, MarketSnapshot.amount_cum).where(
        MarketSnapshot.trade_date == d, MarketSnapshot.scope_code == "TWO_MKT", MarketSnapshot.amount_cum.is_not(None))).all()
    return {m: float(a) for m, a in rows}


def turnover_input(session: Session, d: date, days: list[date]) -> dict | None:
    prev = previous_trade_date(d, days)
    if not prev:
        return None
    cmp = same_time_compare(_bars(session, d), _bars(session, prev), d, prev)
    if not cmp:
        return None
    return {"today_amount": cmp.today_cum, "prev_same_time_amount": cmp.prev_cum, "ratio": round(cmp.ratio, 4), "compare": cmp.label}


def mainline_input(session: Session, d: date, phase: str) -> dict | None:
    cur, _, meta = sec.build_sector_frame(session, d, phase)
    if cur.empty or meta["history_days"] < 5:
        return None
    top = cur.sort_values("pct_chg", ascending=False).head(5)
    if top[["ret3", "ret5"]].isna().any().any():
        return None
    persist = int(((top["ret3"] > 0) & (top["ret5"] > 0)).sum())
    return {"persist": persist, "top_n": 5, "sectors": top["name"].tolist()}


def gather_inputs(session: Session, d: date, phase: str) -> dict:
    days = load_trade_dates(session)
    prev = previous_trade_date(d, days)
    inp: dict = {k: None for k in em.DEFAULT_WEIGHTS}
    ma = session.scalar(select(MarketDaily).where(MarketDaily.trade_date == d, MarketDaily.phase == phase, MarketDaily.scope_code == "ALL_A"))
    if ma and ma.up_count is not None and ma.down_count is not None and (ma.up_count + ma.down_count) > 0:
        inp["advance_decline_ratio"] = {"up": ma.up_count, "down": ma.down_count, "flat": ma.flat_count}
    ok_up, up = pool_state(session, d, "limit_up")
    ok_dn, dn = pool_state(session, d, "limit_down")
    ok_bk, bk = pool_state(session, d, "broken")
    if ok_up and ok_dn:
        inp["limit_up_down"] = {"limit_up": len(up), "limit_down": len(dn)}
    if ok_up:
        mx = max([r.consecutive_days or 1 for r in up], default=1)
        prom = None
        if prev:
            ok_p, pup = pool_state(session, prev, "limit_up")
            if ok_p and pup:
                prom = round(sum(1 for r in up if (r.consecutive_days or 1) >= 2) / len(pup), 4)
        inp["streak_height_promotion"] = {"max_streak": mx, "promotion_rate": prom}
    if ok_up and ok_bk:
        inp["broken_board_rate"] = {"broken": len(bk), "limit_up": len(up)}
    inp["turnover_change"] = turnover_input(session, d, days)
    inp["mainline_persistence"] = mainline_input(session, d, phase)
    return inp


def compute_for_date(session: Session, d: date, phase: str) -> EmotionDaily:
    res = em.compute(gather_inputs(session, d, phase))
    row = session.scalar(select(EmotionDaily).where(EmotionDaily.trade_date == d, EmotionDaily.phase == phase)) or EmotionDaily(trade_date=d, phase=phase)
    row.score, row.level, row.coverage = res.score, res.level, res.coverage
    row.components = {"items": res.components, "note": res.note, "low_coverage": res.low_coverage}
    session.add(row)
    session.flush()
    return row
