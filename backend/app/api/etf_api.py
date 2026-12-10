from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.util import market_block, resolve_date, safe
from app.db import SessionLocal
from app.indicators import etf as ei
from app.models import (EtfBasic, EtfCategory, EtfDaily, EtfFlowEstimate, EtfNav, EtfPortfolio, EtfPremium, EtfShareHistory, EtfWatchlist, SectorDaily)
from app.services.sector_service import pick_phase

router = APIRouter(prefix="/etf")

DIRECTIONS = {"broad": "宽基", "industry": "行业", "theme": "主题", "cross_border": "跨境", "bond": "债券", "commodity": "商品"}


def _f(v):
    return None if v is None else float(v)


def _latest_shares(s, codes=None):
    sub = select(EtfShareHistory.code, func.max(EtfShareHistory.disclosure_date).label("d")).group_by(EtfShareHistory.code).subquery()
    q = select(EtfShareHistory).join(sub, (EtfShareHistory.code == sub.c.code) & (EtfShareHistory.disclosure_date == sub.c.d))
    if codes is not None:
        q = q.where(EtfShareHistory.code.in_(codes))
    return {r.code: r for r in s.scalars(q).all()}


def _sector_map(s, d):
    ph = pick_phase(s, SectorDaily, d, (SectorDaily.sector_type == "industry",))
    if not ph:
        return {}
    return {r.name: r for r in s.scalars(select(SectorDaily).where(SectorDaily.trade_date == d, SectorDaily.phase == ph, SectorDaily.sector_type == "industry")).all()}


def _link(b: EtfBasic, smap: dict):
    names = b.industries or []
    matched = [n for n in names if n in smap]
    unmatched = [n for n in names if n not in smap]
    if not matched:
        return None, names, unmatched
    rs = [smap[n] for n in matched]
    pct = sum(float(r.pct_chg) for r in rs if r.pct_chg is not None) / max(1, len([r for r in rs if r.pct_chg is not None]))
    up = sum(r.up_count or 0 for r in rs)
    dn = sum(r.down_count or 0 for r in rs)
    return {"matched": matched, "pct_chg": pct, "up_ratio": up / (up + dn) if up + dn else None}, names, unmatched


@router.get("/categories")
def categories():
    with SessionLocal() as s:
        cats = s.scalars(select(EtfCategory).order_by(EtfCategory.sort_order)).all()
        cnt = dict(s.execute(select(EtfBasic.category, func.count()).group_by(EtfBasic.category)).all())
        return safe({"categories": [{"code": c.code, "name": c.name, "count": cnt.get(c.code, 0)} for c in cats] + [{"code": "none", "name": "未分类", "count": cnt.get(None, 0)}]})


@router.get("")
def etf_list(category: str | None = None, q: str | None = None, sort: str = "amount", order: str = "desc", watch: bool = False, hold: bool = False,
             date_: str | None = Query(None, alias="date"), limit: int = 300):
    with SessionLocal() as s:
        d, st, _ = resolve_date(s, date_)
        phase = pick_phase(s, EtfDaily, d)
        mk = market_block(st, d, phase)
        if not phase:
            return safe({"market": mk, "available": False, "reason": f"{d} 无 ETF 行情，请点击「刷新 ETF 行情/净值」或顶部「刷新全部数据」", "rows": []})
        qy = select(EtfDaily, EtfBasic).join(EtfBasic, EtfBasic.code == EtfDaily.code).where(EtfDaily.trade_date == d, EtfDaily.phase == phase)
        if category:
            qy = qy.where(EtfBasic.category.is_(None) if category == "none" else EtfBasic.category == category)
        if q:
            qy = qy.where((EtfBasic.code.like(f"%{q}%")) | (EtfBasic.name.like(f"%{q}%")))
        watched = set(s.scalars(select(EtfWatchlist.code)).all())
        holds = {h.code: h for h in s.scalars(select(EtfPortfolio)).all()}
        if watch:
            qy = qy.where(EtfBasic.code.in_(watched or [""]))
        if hold:
            qy = qy.where(EtfBasic.code.in_(list(holds) or [""]))
        pairs = s.execute(qy).all()
        codes = [b.code for _, b in pairs]
        prem = {r.code: r for r in s.scalars(select(EtfPremium).where(EtfPremium.trade_date == d, EtfPremium.phase == phase, EtfPremium.code.in_(codes))).all()} if codes else {}
        sh = _latest_shares(s, codes)
        fe: dict = {}
        for r in s.scalars(select(EtfFlowEstimate).where(EtfFlowEstimate.trade_date == d, EtfFlowEstimate.code.in_(codes))).all():
            fe.setdefault(r.code, {})[r.window_days] = r
        fe_date = s.scalar(select(func.max(EtfFlowEstimate.trade_date)))
        # 同类排名（当日涨跌幅，在已入库的同类 ETF 中）
        by_cat: dict = {}
        for dly, b in pairs:
            by_cat.setdefault(b.category, []).append((float(dly.pct_chg) if dly.pct_chg is not None else None, b.code))
        rank = {}
        for cat, lst in by_cat.items():
            valid = sorted([x for x in lst if x[0] is not None], key=lambda x: -x[0])
            for i, (_, c) in enumerate(valid):
                rank[c] = (i + 1, len(valid))
        rows = []
        for dly, b in pairs:
            p, sr = prem.get(b.code), sh.get(b.code)
            f = fe.get(b.code, {})
            shares = _f(sr.shares) if sr else None
            turnover = (float(dly.volume) / shares * 100) if (shares and dly.volume is not None) else None
            pv = _f(p.premium_pct) if p else None
            rows.append({
                "code": b.code, "name": b.name, "category": b.category, "category_name": DIRECTIONS.get(b.category), "direction": b.direction, "cross_border": b.is_cross_border,
                "price": _f(dly.price), "pct_chg": _f(dly.pct_chg), "amount": _f(dly.amount), "volume": _f(dly.volume), "turnover_rate_est": turnover,
                "nav": _f(p.nav) if p else None, "nav_date": p.nav_date if p else None, "premium_pct": pv, "premium_alert": ei.premium_alert(pv, b.is_cross_border),
                "shares": shares, "shares_date": sr.disclosure_date if sr else None, "scale_est": (shares * float(p.nav)) if (shares and p and p.nav) else None,
                "amount_change_3": _f(f[3].amount_change_pct) if 3 in f else None, "amount_change_5": _f(f[5].amount_change_pct) if 5 in f else None,
                "share_change_3": _f(f[3].share_change_pct) if 3 in f else None, "share_change_5": _f(f[5].share_change_pct) if 5 in f else None,
                "share_change_20": _f(f[20].share_change_pct) if 20 in f else None, "est_net_creation_3": _f(f[3].est_net_creation) if 3 in f else None,
                "rank": rank.get(b.code), "watch": b.code in watched, "hold": b.code in holds,
            })
        keymap = {"amount": "amount", "pct_chg": "pct_chg", "premium": "premium_pct", "share_change_3": "share_change_3", "amount_change_3": "amount_change_3", "scale": "scale_est"}
        k = keymap.get(sort, "amount")
        rows.sort(key=lambda r: (r[k] is None, -(r[k] or 0) if order == "desc" else (r[k] or 0)))
        notes = ["成交额变化、份额变化、净值变化是三个不同的指标：成交额变化只代表交易活跃度，份额变化（交易所披露，T+1 滞后）才是申赎的参考，净值变化反映标的涨跌，均不等同于「资金净流入」。",
                 "换手率、规模为估算：换手率*=成交量/最近披露份额，规模=最近披露份额×最新净值，披露日期见表中份额(披露日)。",
                 "折溢价=(市价-净值)/净值，净值取供应商最新披露日；跨境 ETF 净值滞后、时差汇率明显，折溢价偏离需谨慎解读。"]
        if phase == "intraday":
            notes.append("盘中成交额未收盘，成交额变化不与历史全天值比较，显示为空。")
        return safe({"market": mk, "available": True, "total": len(pairs), "rows": rows[:limit], "notes": notes, "flow_estimate_date": fe_date,
                     "sources": [{"name": "ETF 行情", "source": "sina", "as_of": None, "fetched_at": None}]})


@router.get("/linkage")
def linkage(date_: str | None = Query(None, alias="date"), limit: int = 120):
    with SessionLocal() as s:
        d, st, _ = resolve_date(s, date_)
        phase = pick_phase(s, EtfDaily, d)
        mk = market_block(st, d, phase)
        if not phase:
            return safe({"market": mk, "available": False, "reason": "无 ETF 行情", "rows": []})
        smap = _sector_map(s, d)
        pairs = s.execute(select(EtfDaily, EtfBasic).join(EtfBasic, EtfBasic.code == EtfDaily.code).where(EtfDaily.trade_date == d, EtfDaily.phase == phase,
                                                                                                     EtfBasic.industries.is_not(None)).order_by(EtfDaily.amount.desc().nullslast())).all()
        fe = {}
        for r in s.scalars(select(EtfFlowEstimate).where(EtfFlowEstimate.trade_date == d, EtfFlowEstimate.window_days.in_([1, 3]))).all():
            fe.setdefault(r.code, {})[r.window_days] = r
        out = []
        for dly, b in pairs:
            if not b.industries:
                continue
            ln, names, unmatched = _link(b, smap)
            f = fe.get(b.code, {})
            sig = ei.linkage_signals(_f(dly.pct_chg), ln["pct_chg"] if ln else None, ln["up_ratio"] if ln else None, _f(f[1].amount_change_pct) if 1 in f else None,
                                     _f(f[3].share_change_pct) if 3 in f else None) if ln else []
            out.append({"code": b.code, "name": b.name, "direction": b.direction, "etf_pct": _f(dly.pct_chg), "amount": _f(dly.amount), "linked": names, "matched": ln["matched"] if ln else [],
                        "unmatched": unmatched, "sector_pct": ln["pct_chg"] if ln else None, "sector_up_ratio": ln["up_ratio"] if ln else None, "signals": sig,
                        "status": "ok" if ln else "板块未匹配"})
        out.sort(key=lambda r: (not r["signals"], -(r["amount"] or 0)))
        return safe({"market": mk, "available": True, "rows": out[:limit], "note": "ETF→行业映射来自名称规则草案（etf_mapping.yaml），不是基金合同披露的跟踪指数；匹配不上的显示「板块未匹配」。"})


class WatchIn(BaseModel):
    code: str


@router.post("/watchlist")
def add_watch(b: WatchIn):
    with SessionLocal() as s:
        if not s.get(EtfBasic, b.code):
            raise HTTPException(404, "未找到该 ETF（请先刷新 ETF 行情）")
        if not s.get(EtfWatchlist, b.code):
            s.add(EtfWatchlist(code=b.code))
            s.commit()
        return {"ok": True}


@router.delete("/watchlist/{code}")
def del_watch(code: str):
    with SessionLocal() as s:
        w = s.get(EtfWatchlist, code)
        if w:
            s.delete(w)
            s.commit()
        return {"ok": True}


class HoldIn(BaseModel):
    code: str
    quantity: float
    cost_price: float
    note: str | None = None


@router.get("/holdings/list")
def holdings():
    with SessionLocal() as s:
        d, st, _ = resolve_date(s, None)
        phase = pick_phase(s, EtfDaily, d)
        out = []
        for h in s.scalars(select(EtfPortfolio)).all():
            b = s.get(EtfBasic, h.code)
            px = s.scalar(select(EtfDaily.price).where(EtfDaily.code == h.code, EtfDaily.trade_date == d, EtfDaily.phase == phase)) if phase else None
            px = _f(px)
            out.append({"code": h.code, "name": b.name if b else None, "quantity": float(h.quantity), "cost_price": float(h.cost_price), "price": px, "note": h.note,
                        "market_value": px * float(h.quantity) if px else None, "pnl": (px - float(h.cost_price)) * float(h.quantity) if px else None})
        return safe({"rows": out})


@router.post("/holdings")
def add_hold(b: HoldIn):
    if b.quantity <= 0 or b.cost_price <= 0:
        raise HTTPException(400, "份额与成本价必须大于 0")
    with SessionLocal() as s:
        if not s.get(EtfBasic, b.code):
            raise HTTPException(404, "未找到该 ETF（请先刷新 ETF 行情）")
        s.merge(EtfPortfolio(code=b.code, quantity=b.quantity, cost_price=b.cost_price, note=b.note))
        s.commit()
        return {"ok": True}


@router.delete("/holdings/{code}")
def del_hold(code: str):
    with SessionLocal() as s:
        h = s.get(EtfPortfolio, code)
        if h:
            s.delete(h)
            s.commit()
        return {"ok": True}


@router.get("/{code}")
def etf_detail(code: str, date_: str | None = Query(None, alias="date")):
    with SessionLocal() as s:
        b = s.get(EtfBasic, code)
        if not b:
            raise HTTPException(404, "未找到该 ETF")
        d, st, _ = resolve_date(s, date_)
        hist = s.scalars(select(EtfDaily).where(EtfDaily.code == code, EtfDaily.phase == "close", EtfDaily.trade_date <= d).order_by(EtfDaily.trade_date.desc()).limit(40)).all()[::-1]
        cur_phase = pick_phase(s, EtfDaily, d, (EtfDaily.code == code,))
        cur = s.scalar(select(EtfDaily).where(EtfDaily.code == code, EtfDaily.trade_date == d, EtfDaily.phase == cur_phase)) if cur_phase else None
        navs = s.scalars(select(EtfNav).where(EtfNav.code == code).order_by(EtfNav.nav_date.desc()).limit(40)).all()[::-1]
        prems = s.scalars(select(EtfPremium).where(EtfPremium.code == code, EtfPremium.phase == "close").order_by(EtfPremium.trade_date.desc()).limit(40)).all()[::-1]
        cur_prem = s.scalar(select(EtfPremium).where(EtfPremium.code == code, EtfPremium.trade_date == d, EtfPremium.phase == cur_phase)) if cur_phase else None
        shares = s.scalars(select(EtfShareHistory).where(EtfShareHistory.code == code).order_by(EtfShareHistory.disclosure_date)).all()
        fes = s.scalars(select(EtfFlowEstimate).where(EtfFlowEstimate.code == code, EtfFlowEstimate.trade_date == d).order_by(EtfFlowEstimate.window_days)).all()
        ln, names, unmatched = _link(b, _sector_map(s, d))
        f = {r.window_days: r for r in fes}
        sig = ei.linkage_signals(_f(cur.pct_chg) if cur else None, ln["pct_chg"] if ln else None, ln["up_ratio"] if ln else None,
                                 _f(f[1].amount_change_pct) if 1 in f else None, _f(f[3].share_change_pct) if 3 in f else None) if ln else []
        pv = _f(cur_prem.premium_pct) if cur_prem else None
        return safe({
            "market": market_block(st, d, cur_phase), "code": code, "name": b.name, "category": b.category, "category_name": DIRECTIONS.get(b.category), "direction": b.direction,
            "cross_border": b.is_cross_border, "quote": ({"price": cur.price, "pct_chg": cur.pct_chg, "amount": cur.amount, "volume": cur.volume} if cur else None),
            "premium": {"value": pv, "nav": cur_prem.nav if cur_prem else None, "nav_date": cur_prem.nav_date if cur_prem else None, "alert": ei.premium_alert(pv, b.is_cross_border)},
            "daily": [{"date": r.trade_date, "price": r.price, "pct_chg": r.pct_chg, "amount": r.amount} for r in hist],
            "nav": [{"date": r.nav_date, "unit_nav": r.unit_nav} for r in navs], "premium_history": [{"date": r.trade_date, "premium_pct": r.premium_pct} for r in prems],
            "shares": [{"date": r.disclosure_date, "shares": r.shares, "source": r.source} for r in shares],
            "flow": [{"window": r.window_days, "amount_change_pct": r.amount_change_pct, "share_change_pct": r.share_change_pct, "nav_change_pct": r.nav_change_pct,
                      "est_net_creation": r.est_net_creation, "share_from": r.share_from_date, "share_to": r.share_to_date} for r in fes],
            "linkage": {"linked": names, "unmatched": unmatched, "sector": ln, "signals": sig},
            "notes": (["跨境 ETF：净值披露滞后，且存在时差与汇率影响，溢价/折价仅供参考，不要把它当作套利信号。"] if b.is_cross_border else [])
                     + ["份额为交易所披露数据（T+1 滞后），与成交额变化、净值变化互不等同。"],
            "watch": s.get(EtfWatchlist, code) is not None, "holding": (lambda h: {"quantity": float(h.quantity), "cost_price": float(h.cost_price), "note": h.note} if h else None)(s.get(EtfPortfolio, code)),
        })
