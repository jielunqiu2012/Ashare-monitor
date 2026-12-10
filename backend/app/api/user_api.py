from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from app.api.util import market_block, resolve_date, safe
from app.db import SessionLocal
from app.domain import trading_rules as rules
from app.indicators.portfolio import value_positions
from app.models import (EmotionDaily, EtfBasic, EtfDaily, FundFlow, LimitUpDaily, MarketDaily, Portfolio, PortfolioAccount, PortfolioHistory, SectorDaily, StockBasic, StockDaily, Watchlist)
from app.services import emotion_service as es
from app.services.sector_service import pick_phase

router = APIRouter()
CODE = re.compile(r"^\d{6}$")


def _f(v):
    return None if v is None else float(v)


def latest_quote(s, code: str, d: date) -> dict | None:
    """当日行情；没有当日数据返回 None（不拿旧价冒充）。"""
    ph = pick_phase(s, StockDaily, d, (StockDaily.code == code,))
    if ph:
        r = s.scalar(select(StockDaily).where(StockDaily.code == code, StockDaily.trade_date == d, StockDaily.phase == ph))
        b = s.get(StockBasic, code)
        return {"kind": "stock", "code": code, "name": b.name if b else None, "price": _f(r.price), "pct_chg": _f(r.pct_chg), "amount": _f(r.amount), "turnover_rate": _f(r.turnover_rate),
                "volume_ratio": _f(r.volume_ratio), "main_net_inflow": _f(r.main_net_inflow), "is_suspended": r.is_suspended, "is_st": bool(b and b.is_st), "trade_date": d, "phase": ph}
    ph = pick_phase(s, EtfDaily, d, (EtfDaily.code == code,))
    if ph:
        r = s.scalar(select(EtfDaily).where(EtfDaily.code == code, EtfDaily.trade_date == d, EtfDaily.phase == ph))
        b = s.get(EtfBasic, code)
        return {"kind": "etf", "code": code, "name": b.name if b else None, "price": _f(r.price), "pct_chg": _f(r.pct_chg), "amount": _f(r.amount), "trade_date": d, "phase": ph}
    return None


@router.get("/stocks/search")
def stock_search(q: str, limit: int = 15):
    q = q.strip()
    if not q:
        return {"rows": []}
    with SessionLocal() as s:
        rows = s.scalars(select(StockBasic).where((StockBasic.code.like(f"{q}%")) | (StockBasic.name.like(f"%{q}%"))).order_by(StockBasic.code).limit(limit)).all()
        etfs = s.scalars(select(EtfBasic).where((EtfBasic.code.like(f"{q}%")) | (EtfBasic.name.like(f"%{q}%"))).order_by(EtfBasic.code).limit(limit)).all()
        out = [{"code": r.code, "name": r.name, "board": r.board, "kind": "stock", "is_st": r.is_st} for r in rows] + [{"code": r.code, "name": r.name, "board": "ETF", "kind": "etf", "is_st": False} for r in etfs]
        return {"rows": out[:limit], "hint": None if out else "本地无匹配；请先点击顶部「刷新全部数据」载入股票列表"}


class PosIn(BaseModel):
    code: str
    name: str | None = None
    quantity: float
    cost_price: float
    industry: str | None = None
    is_margin: bool = False
    note: str | None = None


def _name_of(s, code):
    b = s.get(StockBasic, code) or s.get(EtfBasic, code)
    return b.name if b else None


@router.post("/portfolio")
def save_position(p: PosIn):
    if not CODE.match(p.code):
        raise HTTPException(400, "股票代码必须是 6 位数字")
    if p.quantity <= 0 or p.cost_price <= 0:
        raise HTTPException(400, "数量与成本价必须大于 0")
    with SessionLocal() as s:
        s.merge(Portfolio(code=p.code, name=p.name or _name_of(s, p.code), quantity=p.quantity, cost_price=p.cost_price, industry=p.industry, is_margin=p.is_margin, note=p.note))
        s.commit()
    return {"ok": True}


@router.delete("/portfolio/{code}")
def delete_position(code: str):
    with SessionLocal() as s:
        r = s.get(Portfolio, code)
        if r:
            s.delete(r)
            s.commit()
    return {"ok": True}


class AcctIn(BaseModel):
    cash: float | None = None
    margin_debt: float | None = None
    collateral_asset: float | None = None
    net_asset: float | None = None


@router.put("/portfolio/account")
def save_account(a: AcctIn):
    with SessionLocal() as s:
        row = s.get(PortfolioAccount, 1) or PortfolioAccount(id=1)
        row.cash, row.margin_debt, row.collateral_asset, row.net_asset = a.cash, a.margin_debt, a.collateral_asset, a.net_asset
        s.add(row)
        s.commit()
    return {"ok": True}


def _portfolio_view(s):
    d, st, _ = resolve_date(s, None)
    pos = s.scalars(select(Portfolio).order_by(Portfolio.code)).all()
    quotes = {p.code: latest_quote(s, p.code, d) for p in pos}
    base = [{"code": p.code, "name": p.name or (quotes[p.code] or {}).get("name"), "quantity": float(p.quantity), "cost_price": float(p.cost_price), "industry": p.industry, "is_margin": p.is_margin, "note": p.note} for p in pos]
    res = value_positions(base, {c: (q["price"] if q and q["price"] else None) for c, q in quotes.items()})
    for r in res["positions"]:
        q = quotes[r["code"]]
        r["pct_chg"] = q["pct_chg"] if q else None
        r["quote_status"] = "ok" if q else "无当日行情，未估值"
        r["suspended"] = bool(q and q.get("is_suspended"))
        r["is_st"] = bool(q and q.get("is_st"))
    acct = s.get(PortfolioAccount, 1)
    a = {k: _f(getattr(acct, k)) for k in ("cash", "margin_debt", "collateral_asset", "net_asset")} if acct else {}
    summ = res["summary"]
    if a.get("net_asset"):
        summ["position_pct"] = summ["total_market_value"] / a["net_asset"] * 100
    if a.get("margin_debt") and a.get("collateral_asset"):
        summ["maintenance_ratio"] = a["collateral_asset"] / a["margin_debt"] * 100
    return d, st, res, a


@router.get("/portfolio")
def get_portfolio():
    with SessionLocal() as s:
        d, st, res, a = _portfolio_view(s)
        return safe({"market": market_block(st, d, None), "result": res, "account": a,
                     "notes": ["取不到当日现价的持仓不会按成本价估值，标记为「未估值」，汇总只含已估值部分。", "行业需自行填写（免费数据源没有个股行业归属的稳定接口），用于集中度统计。"]})


@router.post("/portfolio/snapshot")
def snapshot():
    with SessionLocal() as s:
        d, st, res, a = _portfolio_view(s)
        if not res["positions"]:
            raise HTTPException(400, "当前没有持仓，无需保存快照")
        row = s.scalar(select(PortfolioHistory).where(PortfolioHistory.snapshot_date == d)) or PortfolioHistory(snapshot_date=d)
        row.summary, row.positions = safe(res["summary"]), safe(res["positions"])
        s.add(row)
        s.commit()
    return {"ok": True, "date": d}


# ---------------- watchlist ----------------
def anomalies(q: dict | None, pools: set[str]) -> list[dict]:
    if q is None:
        return []
    out = []
    pct = q.get("pct_chg")
    if pct is not None and abs(pct) >= 5:
        out.append({"code": "big_move", "level": "warn", "text": f"涨跌幅 {pct:+.2f}%，绝对值 ≥ 5%"})
    if (q.get("volume_ratio") or 0) >= 3:
        out.append({"code": "volume_ratio", "level": "warn", "text": f"量比 {q['volume_ratio']:.2f}，≥ 3 倍放量"})
    if (q.get("turnover_rate") or 0) >= 15:
        out.append({"code": "turnover", "level": "info", "text": f"换手率 {q['turnover_rate']:.1f}%，≥ 15%"})
    for pt, label, lv in (("limit_up", "涨停池", "hot"), ("limit_down", "跌停池", "bad"), ("broken", "炸板池", "warn")):
        if pt in pools:
            out.append({"code": f"pool_{pt}", "level": lv, "text": f"今日在{label}"})
    if q.get("is_suspended"):
        out.append({"code": "suspended", "level": "info", "text": "停牌/无成交"})
    if q.get("is_st"):
        out.append({"code": "st", "level": "info", "text": f"ST 股票，涨跌停幅度 {rules.limit_pct(q['code'], q.get('name')):.0f}%"})
    return out


class WatchIn(BaseModel):
    code: str
    group_name: str | None = None
    note: str | None = None


@router.post("/watchlist")
def add_watch(w: WatchIn):
    if not CODE.match(w.code):
        raise HTTPException(400, "代码必须是 6 位数字")
    with SessionLocal() as s:
        if s.scalar(select(Watchlist).where(Watchlist.code == w.code)):
            raise HTTPException(409, "已在自选股中")
        s.add(Watchlist(code=w.code, name=_name_of(s, w.code), group_name=w.group_name or "默认", note=w.note))
        s.commit()
    return {"ok": True}


@router.delete("/watchlist/{wid}")
def del_watch(wid: int):
    with SessionLocal() as s:
        r = s.get(Watchlist, wid)
        if r:
            s.delete(r)
            s.commit()
    return {"ok": True}


@router.get("/watchlist")
def get_watchlist():
    with SessionLocal() as s:
        d, st, _ = resolve_date(s, None)
        pools: dict[str, set] = {}
        for c, p in s.execute(select(LimitUpDaily.code, LimitUpDaily.pool_type).where(LimitUpDaily.trade_date == d)).all():
            pools.setdefault(c, set()).add(p)
        rows = []
        flows = {}
        for r in s.scalars(select(FundFlow).where(FundFlow.trade_date == d, FundFlow.entity_type == "stock")).all():
            flows.setdefault(r.entity_code, {})[r.window_days] = float(r.net_inflow) if r.net_inflow is not None else None
        for w in s.scalars(select(Watchlist).order_by(Watchlist.group_name, Watchlist.code)).all():
            q = latest_quote(s, w.code, d)
            b = s.get(StockBasic, w.code)
            rows.append({"id": w.id, "code": w.code, "name": w.name or (q or {}).get("name"), "group": w.group_name, "note": w.note, "board": b.board if b else None, "quote": q,
                         "stale": q is None, "anomalies": anomalies(q, pools.get(w.code, set())), "limit_pct": rules.limit_pct(w.code, w.name) if b else None,
                         "flow": flows.get(w.code)})
        groups = sorted({r["group"] for r in rows})
        return safe({"market": market_block(st, d, None), "rows": rows, "groups": groups,
                     "notes": ["异动规则：涨跌幅 ≥5%、量比 ≥3、换手率 ≥15%、在涨停/跌停/炸板池、停牌、ST。", "没有当日行情的标的显示「无当日行情」，不拿旧数据冒充。个股资金流为同花顺口径，需在资金流向页触发个股资金流刷新。"]})


# ---------------- review ----------------
@router.get("/review")
def review(days: int = 30):
    with SessionLocal() as s:
        d, st, dl = resolve_date(s, None)
        ds = [x for x in dl if x <= d][-days:]
        out = []
        for x in ds:
            md = {r.scope_code: r for r in s.scalars(select(MarketDaily).where(MarketDaily.trade_date == x)).all() if r.phase == (pick_phase(s, MarketDaily, x) or "close")}
            ems = s.scalars(select(EmotionDaily).where(EmotionDaily.trade_date == x)).all()
            em = next((r for r in ems if r.phase == "close"), ems[0] if ems else None)
            pc = {}
            for k in ("limit_up", "limit_down", "broken"):
                ok, rows = es.pool_state(s, x, k)
                pc[k] = len(rows) if ok else None
            a = md.get("ALL_A")
            out.append({"date": x, "sh_pct": _f(md["sh000001"].pct_chg) if "sh000001" in md else None, "sh_close": _f(md["sh000001"].close) if "sh000001" in md else None,
                        "amount": _f(md["TWO_MKT"].amount) if "TWO_MKT" in md else None, "up": a.up_count if a else None, "down": a.down_count if a else None,
                        "limit_up": pc["limit_up"], "limit_down": pc["limit_down"], "broken": pc["broken"], "emotion": _f(em.score) if em else None, "emotion_level": em.level if em else None,
                        "coverage": _f(em.coverage) if em else None})
        return safe({"market": market_block(st, d, None), "rows": out, "note": "涨跌家数仅在当日刷新时记录，历史日期无法补取；涨跌停池供应商仅保留约 30 个交易日。空白 = 不可用，不是 0。"})


@router.get("/review/day")
def review_day(date_: str):
    with SessionLocal() as s:
        d, st, dl = resolve_date(s, date_)
        ems = s.scalars(select(EmotionDaily).where(EmotionDaily.trade_date == d)).all()
        em = next((r for r in ems if r.phase == "close"), ems[0] if ems else None)
        ok, up = es.pool_state(s, d, "limit_up")
        sp = pick_phase(s, SectorDaily, d, (SectorDaily.sector_type == "industry",))
        sec = s.scalars(select(SectorDaily).where(SectorDaily.trade_date == d, SectorDaily.phase == sp, SectorDaily.sector_type == "industry").order_by(SectorDaily.pct_chg.desc())).all() if sp else []
        return safe({"date": d, "emotion": {"score": em.score, "level": em.level, "coverage": em.coverage, "components": em.components["items"], "note": em.components["note"]} if em else None,
                     "limit_up": [{"code": r.code, "name": r.name, "consecutive_days": r.consecutive_days, "industry": r.industry, "first_time": r.first_time} for r in sorted(up, key=lambda r: -(r.consecutive_days or 1))[:30]] if ok else None,
                     "sectors_top": [{"name": r.name, "pct_chg": r.pct_chg, "score": r.score} for r in sec[:8]], "sectors_bottom": [{"name": r.name, "pct_chg": r.pct_chg} for r in sec[-5:][::-1]]})
