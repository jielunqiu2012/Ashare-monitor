from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import func, select

from app.api.util import market_block, resolve_date, safe
from app.db import SessionLocal
from app.indicators import sector_strength as ss
from app.models import FundFlow
from app.providers.parsers import THS_CALIBER
from app.services import sector_service as sec
from app.services.sector_service import pick_phase

router = APIRouter()


@router.get("/fund-flow")
def fund_flow(type: str = "industry", window: int = 1, date_: str | None = Query(None, alias="date"), limit: int = 200):
    if type not in ("industry", "concept", "stock") or window not in (1, 3, 5):
        raise HTTPException(400, "type 取 industry/concept/stock，window 取 1/3/5")
    with SessionLocal() as s:
        d, st, _ = resolve_date(s, date_)
        phase = pick_phase(s, FundFlow, d, (FundFlow.entity_type == type, FundFlow.window_days == window))
        mk = market_block(st, d, phase)
        mflow_phase = pick_phase(s, FundFlow, d, (FundFlow.entity_type == "market",))
        mrow = s.scalar(select(FundFlow).where(FundFlow.trade_date == d, FundFlow.entity_type == "market", FundFlow.phase == mflow_phase)) if mflow_phase else None
        market = {"net_inflow": float(mrow.net_inflow), "caliber": mrow.caliber, "source": mrow.source} if mrow and mrow.net_inflow is not None else None
        base = {"market": mk, "caliber": THS_CALIBER, "type": type, "window": window, "market_flow": market}
        if phase is None:
            hint = "个股资金流较慢，请在本页点击「刷新个股资金流」单独触发" if type == "stock" else "请点击顶部「刷新全部数据」"
            return safe({**base, "available": False, "reason": f"{d} 无该类型/窗口的资金流数据。{hint}（供应商只提供最新一期，历史日期无法补取）", "rows": []})
        rows = s.scalars(select(FundFlow).where(FundFlow.trade_date == d, FundFlow.phase == phase, FundFlow.entity_type == type, FundFlow.window_days == window)
                         .order_by(FundFlow.net_inflow.desc().nullslast()).limit(limit if type != "stock" else min(limit, 300))).all()
        total = s.scalar(select(func.count()).select_from(FundFlow).where(FundFlow.trade_date == d, FundFlow.phase == phase, FundFlow.entity_type == type, FundFlow.window_days == window))
        ref = s.scalar(select(func.count()).select_from(FundFlow).where(FundFlow.trade_date == d, FundFlow.phase == phase, FundFlow.entity_type == type, FundFlow.window_days == 1)) if window != 1 else total
        warn = None
        if window != 1 and ref and total < 0.8 * ref:
            warn = f"{window}日榜单仅 {total}/{ref} 项（供应商返回不完整），排名仅覆盖返回部分"
        first = rows[0] if rows else None
        return safe({**base, "available": True, "warning": warn, "total": total, "coverage_ratio": (total / ref) if ref else None,
                     "rows": [{"code": r.entity_code, "name": r.entity_name, "net_inflow": r.net_inflow, "inflow": r.inflow, "outflow": r.outflow, "pct_chg": r.pct_chg} for r in rows],
                     "sources": [{"name": "资金流向", "source": first.source if first else None, "as_of": first.as_of if first else None, "fetched_at": first.fetched_at if first else None}]})


@router.get("/mainline")
def mainline(date_: str | None = Query(None, alias="date")):
    with SessionLocal() as s:
        d, st, _ = resolve_date(s, date_)
        from app.models import SectorDaily

        phase = pick_phase(s, SectorDaily, d, (SectorDaily.sector_type == "industry",))
        mk = market_block(st, d, phase)
        if phase is None:
            return safe({"market": mk, "available": False, "reason": f"{d} 无行业板块数据，请点击顶部「刷新全部数据」"})
        res = sec.score_frame(s, d, phase)
        fr = res["frame"].sort_values("score", ascending=False, na_position="last")
        rows = [{"rank": i + 1, "name": r["name"], "score": r["score"], "coverage": r["coverage"], "pct_chg": r["pct_chg"], "amount": r["amount"], "net_inflow": r["net_inflow"],
                 "up": r["up"], "down": r["down"], "ret3": r["ret3"], "ret5": r["ret5"], "share_change": r["share_change"], "detail": r["detail"]} for i, r in enumerate(fr.to_dict("records"))]
        w = sec.get_weights(s)
        notes = ["资金流向为同花顺供应商口径，不代表真实机构资金。",
                 "概念板块暂无稳定的成交额/涨跌家数数据，不参与评分，仅在「资金流向」页展示。"]
        if res["meta"]["history_days"] < 5:
            notes.append(f"板块历史仅 {res['meta']['history_days']} 个交易日，3日/5日持续性因子覆盖率不足。")
        if phase == "intraday":
            notes.append("盘中评分，成交额因子用「占比相对近5日平均占比」近似，避免与历史全天成交额比较。")
        return safe({"market": mk, "available": True, "rows": rows, "trend": res["trend"], "weights": [{"key": k, "name": ss.FACTOR_NAMES[k], "weight": v, "formula": ss.FORMULAS[k]} for k, v in w.items()],
                     "history_days": res["meta"]["history_days"], "notes": notes, "sources": [{"name": "行业板块", "source": "ths", "as_of": None, "fetched_at": None}]})
