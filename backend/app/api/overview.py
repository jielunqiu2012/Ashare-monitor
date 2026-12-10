from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.util import market_block, resolve_date, safe, src
from app.db import SessionLocal
from app.domain.market_clock import previous_trade_date
from app.models import EmotionDaily, FundFlow, MarketDaily, SectorDaily
from app.providers.parsers import INDEX_CODES
from app.services import emotion_service as es
from app.services.sector_service import pick_phase

router = APIRouter()


@router.get("/state")
def state():
    with SessionLocal() as s:
        d, st, _ = resolve_date(s, None)
        return safe({"market": market_block(st, d, pick_phase(s, MarketDaily, d, (MarketDaily.scope_code == "ALL_A",)))})


@router.get("/dates")
def dates(limit: int = 60):
    with SessionLocal() as s:
        d, st, days = resolve_date(s, None)
        ds = [x for x in days if x <= d][-limit:]
        have = set(s.scalars(select(MarketDaily.trade_date).where(MarketDaily.scope_code == "ALL_A").distinct()).all()) | set(s.scalars(select(EmotionDaily.trade_date).distinct()).all())
        return safe({"latest": d, "dates": [{"date": x, "has_data": x in have} for x in reversed(ds)]})


def _num(v):
    return None if v is None else float(v)


@router.get("/overview")
def overview(date_: str | None = Query(None, alias="date")):
    with SessionLocal() as s:
        d, st, days = resolve_date(s, date_)
        phase = pick_phase(s, MarketDaily, d, (MarketDaily.scope_code == "ALL_A",)) or pick_phase(s, MarketDaily, d)
        mk = market_block(st, d, phase)
        if phase is None:
            return safe({"market": mk, "available": False, "reason": f"{d} 暂无市场数据，请点击顶部「刷新全部数据」（历史日期只有刷新时覆盖到的日期才有数据）"})
        rows = {r.scope_code: r for r in s.scalars(select(MarketDaily).where(MarketDaily.trade_date == d, MarketDaily.phase == phase)).all()}
        indexes = [{"code": c, "name": n, "close": _num(rows[c].close), "pct_chg": _num(rows[c].pct_chg), "amount": _num(rows[c].amount)} for c, n in INDEX_CODES.items() if c in rows]
        tm = rows.get("TWO_MKT")
        turnover = {"available": False, "reason": "缺少两市成交额数据"}
        if tm and tm.amount is not None:
            prev = previous_trade_date(d, days)
            sc = es.turnover_input(s, d, days)
            turnover = {"available": True, "amount": _num(tm.amount), "partial": phase == "intraday",
                        "same_time": ({"ratio": sc["ratio"], "change_pct": round((sc["ratio"] - 1) * 100, 2), "today": sc["today_amount"], "prev": sc["prev_same_time_amount"], "label": sc["compare"]}
                                      if sc else {"available": False, "reason": f"缺少 {prev} 同刻累计数据，不做对比（不会拿前日全天值比较）"}),
                        "yoy": {"available": False, "reason": "盘中累计成交额不与去年全天成交额比较，收盘后再看"}}
            if phase == "close":
                ly = d.replace(year=d.year - 1) if not (d.month == 2 and d.day == 29) else d - timedelta(days=365)
                cand = s.scalars(select(MarketDaily).where(MarketDaily.scope_code == "TWO_MKT", MarketDaily.phase == "close", MarketDaily.trade_date <= ly,
                                                           MarketDaily.trade_date >= ly - timedelta(days=7), MarketDaily.amount.is_not(None)).order_by(MarketDaily.trade_date.desc())).first()
                turnover["yoy"] = ({"available": True, "date": cand.trade_date, "amount": _num(cand.amount), "change_pct": round((float(tm.amount) / float(cand.amount) - 1) * 100, 2)} if cand
                                   else {"available": False, "reason": "无去年同日成交额数据"})
        a = rows.get("ALL_A")
        breadth = ({"available": True, "up": a.up_count, "down": a.down_count, "flat": a.flat_count, "suspended": a.suspended_count, "amount": _num(a.amount), "note": a.note}
                   if a else {"available": False, "reason": "该日期无全市场涨跌家数（只有刷新当日行情才会记录；历史日期无法补取）"})
        pools = {}
        for k in ("limit_up", "limit_down", "broken"):
            ok, pr = es.pool_state(s, d, k)
            pools[k] = len(pr) if ok else None
        pool_reason = None if all(v is not None for v in pools.values()) else "部分涨跌停池未取到（供应商仅保留约 30 个交易日或接口失败）"
        top = streak = None
        ok, up = es.pool_state(s, d, "limit_up")
        if ok and up:
            mx = max((r.consecutive_days or 1) for r in up)
            streak = {"max": mx, "names": [r.name for r in up if (r.consecutive_days or 1) == mx][:5]}
        sp = pick_phase(s, SectorDaily, d, (SectorDaily.sector_type == "industry",))
        sectors = None
        if sp:
            sr = s.scalars(select(SectorDaily).where(SectorDaily.trade_date == d, SectorDaily.phase == sp, SectorDaily.sector_type == "industry").order_by(SectorDaily.pct_chg.desc())).all()
            sectors = {"top": [{"name": r.name, "pct_chg": _num(r.pct_chg), "score": _num(r.score)} for r in sr[:5]], "bottom": [{"name": r.name, "pct_chg": _num(r.pct_chg)} for r in sr[-5:][::-1]]}
        em_rows = s.scalars(select(EmotionDaily).where(EmotionDaily.trade_date == d)).all()
        em = next((r for r in em_rows if r.phase == "close"), em_rows[0] if em_rows else None)
        ff = s.scalar(select(FundFlow).where(FundFlow.trade_date == d, FundFlow.entity_type == "market", FundFlow.phase == phase))
        return safe({
            "market": mk, "available": True, "indexes": indexes, "turnover": turnover, "breadth": breadth,
            "pools": {**pools, "reason": pool_reason}, "streak": streak, "sectors": sectors,
            "emotion": ({"score": _num(em.score), "level": em.level, "coverage": _num(em.coverage), "note": em.components.get("note")} if em else None),
            "market_flow": ({"net_inflow": _num(ff.net_inflow), "caliber": ff.caliber} if ff else None),
            "sources": src(("指数行情", rows.get("sh000001")), ("全市场个股行情", a), ("两市成交额", tm), ("行业板块", None)),
            "cross_check": None,
        })


@router.get("/emotion")
def emotion(date_: str | None = Query(None, alias="date"), days: int = 30):
    with SessionLocal() as s:
        d, st, dl = resolve_date(s, date_)
        rows = s.scalars(select(EmotionDaily).where(EmotionDaily.trade_date <= d).order_by(EmotionDaily.trade_date.desc(), EmotionDaily.phase)).all()
        by: dict[date, EmotionDaily] = {}
        for r in rows:
            cur = by.get(r.trade_date)
            if cur is None or (r.phase == "close" and cur.phase != "close"):
                by[r.trade_date] = r
        hist = [{"date": x, "score": _num(r.score), "level": r.level, "coverage": _num(r.coverage), "phase": r.phase} for x, r in sorted(by.items())][-days:]
        cur = by.get(d)
        mk = market_block(st, d, cur.phase if cur else None)
        if cur is None:
            return safe({"market": mk, "available": False, "reason": f"{d} 尚无情绪评分，请点击顶部「刷新全部数据」", "history": hist})
        return safe({"market": mk, "available": cur.score is not None, "reason": None if cur.score is not None else cur.components.get("note"), "score": _num(cur.score), "level": cur.level,
                     "coverage": _num(cur.coverage), "low_coverage": cur.components.get("low_coverage"), "note": cur.components.get("note"), "components": cur.components["items"],
                     "history": hist, "levels": [{"range": "80-100", "label": "极度活跃"}, {"range": "60-79", "label": "偏强"}, {"range": "40-59", "label": "震荡分化"},
                                                 {"range": "20-39", "label": "偏弱"}, {"range": "0-19", "label": "恐慌退潮"}],
                     "sources": [{"name": "情绪评分(本地计算)", "source": "computed", "as_of": None, "fetched_at": cur.computed_at}]})
