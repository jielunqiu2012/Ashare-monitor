"""采集入库模块。每个 run_* 使用自己的 Session，可在同一阶段并行执行。

原则：取不到就报错/标记不可用，绝不用旧数据或默认值冒充；盘中与收盘数据 phase 分开存储。"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.domain import trading_rules as rules
from app.domain.market_clock import SHANGHAI, MarketState, now_cn, previous_trade_date
from app.indicators import etf as etf_ind
from app.models import (RefreshLog, EtfBasic, EtfDaily, EtfFlowEstimate, EtfNav, EtfPortfolio, EtfPremium, EtfShareHistory, EtfWatchlist, FundFlow,
                        LimitUpDaily, MarketDaily, MarketSnapshot, SectorDaily, StockBasic, StockDaily)
from app.providers import parsers as P
from app.providers import provider as prov
from app.services import emotion_service
from app.services.common import clean, current_state, df_rows, ensure_calendar, record, resolve_phase, upsert
from app.services.etf_mapping import classify_etf

log = logging.getLogger("ingest")
INDEX_SYMBOLS = list(P.INDEX_CODES)


@dataclass
class Ctx:
    now: datetime
    state: MarketState
    days: list[date]
    trade_date: date
    phase: str
    prev_date: date | None
    params: dict = field(default_factory=dict)


@dataclass
class ModResult:
    status: str  # ok / partial / error
    message: str
    rows: int = 0
    notes: list[str] = field(default_factory=list)


def make_ctx(session: Session, params: dict | None = None) -> Ctx:
    ensure_calendar(session)
    now = now_cn()
    state, days = current_state(session, now)
    td = state.last_trade_date
    if td is None:
        raise RuntimeError("无法确定最近交易日（交易日历为空）")
    if state.today_is_trading_day and state.state != "pre_open":
        td = now.date()
    return Ctx(now, state, days, td, resolve_phase(td, now, state), previous_trade_date(td, days), params or {})


def _try(fn, *a):
    try:
        return fn(*a), None
    except Exception as e:  # noqa: BLE001
        return None, e


def _as_of(d: date, time_strs) -> datetime | None:
    try:
        t = max(str(x) for x in time_strs if x)
        h, m, s = (int(x) for x in t.split(":"))
        return datetime(d.year, d.month, d.day, h, m, s, tzinfo=SHANGHAI)
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ market
def run_market(ctx: Ctx) -> ModResult:
    notes: list[str] = []
    with ThreadPoolExecutor(8) as ex:
        f_sina = ex.submit(_try, prov.spot_sina)
        f_tx = ex.submit(_try, prov.spot_tx)
        f_legu = ex.submit(_try, prov.legu)
        f_idx = {s: ex.submit(_try, prov.index_minute, s) for s in INDEX_SYMBOLS}
        f_hist = {s: ex.submit(_try, prov.index_daily, s) for s in ("sh000001", "sz399106")}
    spot, e = f_sina.result()
    if e:
        raise e
    tx, e_tx = f_tx.result()
    legu, e_legu = f_legu.result()
    if e_tx:
        notes.append(f"腾讯行情失败（换手率/量比/主力净流入不可用）：{e_tx}")
    d, ph = ctx.trade_date, ctx.phase
    as_of = _as_of(d, spot["time"].tolist()) if d == ctx.now.date() else None
    rows = 0
    with SessionLocal() as s:
        if tx is not None:
            spot = spot.merge(tx, on="code", how="left")
        else:
            for c in ("turnover_rate", "volume_ratio", "main_net_inflow"):
                spot[c] = None
        spot["board"] = spot["code"].map(rules.board_of)
        s.execute(delete(StockDaily).where(StockDaily.trade_date == d, StockDaily.phase == ph))
        sd = [{"trade_date": d, "phase": ph, "code": r["code"], "price": clean(r["price"]), "prev_close": clean(r["prev_close"]), "pct_chg": clean(r["pct_chg"]),
               "amount": clean(r["amount"]), "volume": clean(r["volume"]), "turnover_rate": clean(r.get("turnover_rate")), "volume_ratio": clean(r.get("volume_ratio")),
               "main_net_inflow": clean(r.get("main_net_inflow")), "is_suspended": bool(r["is_suspended"]), "source": "sina+tencent" if tx is not None else "sina", "as_of": as_of}
              for r in spot.to_dict("records")]
        rows += upsert(s, StockDaily, sd, "uq_stock_daily_key", ["price", "prev_close", "pct_chg", "amount", "volume", "turnover_rate", "volume_ratio", "main_net_inflow", "is_suspended", "source", "as_of"])
        basic = [{"code": r["code"], "name": r["name"], "board": r["board"], "is_st": rules.is_st(r["name"]), "is_delisting": rules.is_delisting(r["name"])} for r in spot.to_dict("records")]
        _upsert_pk(s, StockBasic, basic)
        act = spot[~spot["is_suspended"]]
        up, dn = int((act["pct_chg"] > 0).sum()), int((act["pct_chg"] < 0).sum())
        flat = int((act["pct_chg"] == 0).sum())
        upsert(s, MarketDaily, [{"trade_date": d, "phase": ph, "scope_code": "ALL_A", "name": "全部A股(含北交所)", "up_count": up, "down_count": dn, "flat_count": flat,
                                 "suspended_count": int(spot["is_suspended"].sum()), "amount": float(spot["amount"].sum()), "source": "sina", "as_of": as_of,
                                 "note": "涨跌家数含北交所，停牌不计入"}], "uq_market_daily_key",
               ["up_count", "down_count", "flat_count", "suspended_count", "amount", "source", "as_of", "note", "name"])
        if tx is not None:
            net = float(pd.to_numeric(spot["main_net_inflow"], errors="coerce").sum())
            upsert(s, FundFlow, [{"trade_date": d, "phase": ph, "entity_type": "market", "entity_code": "ALL_A", "entity_name": "全部A股", "window_days": 1,
                                  "net_inflow": net, "caliber": P.TENCENT_FLOW_CALIBER, "source": "tencent", "as_of": as_of}], "uq_fund_flow_key", ["net_inflow", "caliber", "source", "as_of"])
        if legu:
            lu, ld = clean(legu.get("上涨")), clean(legu.get("下跌"))
            nb = spot[spot["board"] != "北交所"]
            nbact = nb[~nb["is_suspended"]]
            sup, sdn = int((nbact["pct_chg"] > 0).sum()), int((nbact["pct_chg"] < 0).sum())
            if lu and ld:
                diff = abs(sup - float(lu)) / max(float(lu), 1)
                notes.append(f"涨跌家数交叉校验（Legu 不含北交所，新浪已剔除北交所）：新浪 上涨={sup} 下跌={sdn}；乐咕 上涨={int(float(lu))} 下跌={int(float(ld))}"
                             + ("；差异超过 3%，仅供参考（统计时点与口径略有不同）" if diff > 0.03 else ""))
        elif e_legu:
            notes.append(f"乐咕交叉校验不可用：{e_legu}")
        rows += _write_index_data(s, ctx, f_idx, f_hist, notes)
        status = "ok" if not [n for n in notes if "失败" in n or "不可用" in n] else "partial"
        record(s, "market", status, f"个股 {len(spot)} 只，阶段 {ph}；" + "；".join(notes), rows, trade_date=d, phase=ph)
        s.commit()
    return ModResult(status, f"个股行情 {len(spot)} 只（{d}，{ph}）", rows, notes)


def _upsert_pk(s: Session, model, rows: list[dict]):
    from sqlalchemy.dialects.postgresql import insert

    for i in range(0, len(rows), 2000):
        st = insert(model.__table__).values(rows[i : i + 2000])
        st = st.on_conflict_do_update(index_elements=[list(model.__table__.primary_key.columns)[0]], set_={c: st.excluded[c] for c in rows[0] if c != "code"})
        s.execute(st)


def _write_index_data(s: Session, ctx: Ctx, f_idx, f_hist, notes) -> int:
    rows = 0
    frames: dict[str, pd.DataFrame] = {}
    for sym, f in f_idx.items():
        df, e = f.result()
        if e:
            notes.append(f"指数分钟线失败 {sym}：{e}")
        else:
            frames[sym] = df
    snap, daily = [], []
    for sym, df in frames.items():
        for r in df.to_dict("records"):
            snap.append({"trade_date": r["trade_date"], "minute_of_day": int(r["minute_of_day"]), "scope_code": sym, "amount_cum": float(r["amount_cum"]), "price": float(r["close"]), "source": "sina_index"})
        g = df.groupby("trade_date").agg(close=("close", "last"), amount=("amount", "sum")).reset_index()
        g["pct"] = (g["close"] / g["close"].shift(1) - 1) * 100
        for r in g.to_dict("records"):
            td = r["trade_date"]
            if td > ctx.trade_date or (td == ctx.trade_date and False):
                continue
            ph = ctx.phase if td == ctx.trade_date else "close"
            daily.append({"trade_date": td, "phase": ph, "scope_code": sym, "name": P.INDEX_CODES[sym], "close": r["close"], "pct_chg": clean(r["pct"]), "amount": r["amount"], "source": "sina_index"})
    if "sh000001" in frames and "sz399106" in frames:
        a, b = frames["sh000001"], frames["sz399106"]
        m = a.merge(b, on=["trade_date", "minute_of_day"], suffixes=("_a", "_b"))
        m["cum"] = m["amount_cum_a"] + m["amount_cum_b"]
        for r in m.to_dict("records"):
            snap.append({"trade_date": r["trade_date"], "minute_of_day": int(r["minute_of_day"]), "scope_code": "TWO_MKT", "amount_cum": float(r["cum"]), "price": None, "source": "sina_index"})
        g = m.groupby("trade_date")["cum"].max().reset_index()
        for r in g.to_dict("records"):
            td = r["trade_date"]
            if td > ctx.trade_date:
                continue
            ph = ctx.phase if td == ctx.trade_date else "close"
            daily.append({"trade_date": td, "phase": ph, "scope_code": "TWO_MKT", "name": "沪深两市(上证综指+深证综指)", "amount": r["cum"], "source": "sina_index",
                          "note": "上证指数+深证综指成交额之和；盘中为累计值"})
    for r in daily:
        for k in ("close", "pct_chg", "amount"):
            r.setdefault(k, None)
    rows += upsert(s, MarketSnapshot, snap, "uq_market_snapshot_key", ["amount_cum", "price", "source"])
    rows += upsert(s, MarketDaily, daily, "uq_market_daily_key", ["name", "close", "pct_chg", "amount", "source", "note"])
    # 历史全天成交额（腾讯日线）用于「同比去年同日」，只写收盘阶段、早于今日的日期
    hist_rows = []
    hs = {k: f.result() for k, f in f_hist.items()}
    if all(v[1] is None for v in hs.values()):
        a, b = hs["sh000001"][0], hs["sz399106"][0]
        m = a.merge(b, on="trade_date", suffixes=("_a", "_b"))
        m = m[m["trade_date"] >= ctx.trade_date - timedelta(days=800)]
        for r in m.to_dict("records"):
            if r["trade_date"] >= ctx.trade_date:
                continue
            hist_rows.append({"trade_date": r["trade_date"], "phase": "close", "scope_code": "TWO_MKT", "name": "沪深两市(上证综指+深证综指)", "amount": r["amount_a"] + r["amount_b"],
                              "source": "tencent_index_daily", "note": "上证指数+深证综指成交额之和"})
        for r in hist_rows:
            r.update(close=None, pct_chg=None)
        # 不覆盖 sina 分钟线算出的近期值（来源不同口径可能略有差异）：仅插入不存在的
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        for i in range(0, len(hist_rows), 1000):
            st = pg_insert(MarketDaily.__table__).values(hist_rows[i : i + 1000]).on_conflict_do_nothing(constraint="uq_market_daily_key")
            s.execute(st)
        rows += len(hist_rows)
    else:
        notes.append("腾讯指数日线失败（同比去年同日不可用）")
    return rows


# ------------------------------------------------------------------ limit pools
POOL_KINDS = ("limit_up", "limit_down", "broken")


def fetch_pools(s: Session, d: date, phase: str, must_have_limit_up: bool = False) -> list[str]:
    out = []
    with ThreadPoolExecutor(3) as ex:
        futs = {k: ex.submit(_try, prov.pool, k, d) for k in POOL_KINDS}
    for k, f in futs.items():
        df, e = f.result()
        if e:
            record(s, "limit_pools", "error", str(e)[:300], ref=k, trade_date=d, phase=phase)
            out.append(f"{k}失败")
            continue
        if k == "limit_up" and df.empty and must_have_limit_up:
            record(s, "limit_pools", "partial", "涨停池返回空（可能超出供应商保留期），视为不可用", ref=k, trade_date=d, phase=phase)
            out.append("涨停池为空")
            continue
        s.execute(delete(LimitUpDaily).where(LimitUpDaily.trade_date == d, LimitUpDaily.pool_type == k))
        rows = []
        for r in df_rows(df):
            rows.append({"trade_date": d, "phase": phase, "pool_type": k, "code": r["code"], "name": r["name"], "pct_chg": r["pct_chg"], "amount": r["amount"],
                         "consecutive_days": int(r["consecutive_days"]) if r["consecutive_days"] is not None else None, "first_time": r["first_time"], "last_time": r["last_time"],
                         "broken_count": int(r["broken_count"]) if r["broken_count"] is not None else None, "industry": r["industry"], "stat": r["stat"], "source": "eastmoney"})
        upsert(s, LimitUpDaily, rows, "uq_limit_up_key", ["name", "pct_chg", "amount", "consecutive_days", "first_time", "last_time", "broken_count", "industry", "stat"])
        record(s, "limit_pools", "ok", f"{len(rows)} 条", len(rows), ref=k, trade_date=d, phase=phase)
        out.append(f"{k}={len(rows)}")
    return out


def run_limit_pools(ctx: Ctx) -> ModResult:
    with SessionLocal() as s:
        out = fetch_pools(s, ctx.trade_date, ctx.phase)
        s.commit()
    bad = [x for x in out if "失败" in x]
    return ModResult("partial" if bad else "ok", f"涨跌停/炸板池：{'、'.join(out)}（{ctx.trade_date}，{ctx.phase}）")


# ------------------------------------------------------------------ sectors
def _store_flows(s: Session, ctx: Ctx, kind: str, notes: list[str]) -> int:
    n = 0
    expect = None
    for w in (1, 3, 5):
        df, e = _try(prov.group_flow, kind, w)
        if e:
            notes.append(f"{kind} {w}日资金流失败：{e}")
            record(s, f"flow_{kind}", "error", str(e)[:300], ref=str(w), trade_date=ctx.trade_date, phase=ctx.phase)
            continue
        expect = expect or len(df) if w == 1 else expect
        if w != 1 and expect and len(df) < 0.8 * expect:
            notes.append(f"{kind} {w}日资金流仅返回 {len(df)}/{expect} 行（供应商返回不完整），该窗口覆盖率不足")
        rows = [{"trade_date": ctx.trade_date, "phase": ctx.phase, "entity_type": kind, "entity_code": r["name"], "entity_name": r["name"], "window_days": w,
                 "net_inflow": clean(r["net_inflow"]), "inflow": clean(r["inflow"]), "outflow": clean(r["outflow"]), "pct_chg": clean(r["pct_chg"]),
                 "caliber": P.THS_CALIBER, "source": "ths"} for r in df.to_dict("records")]
        n += upsert(s, FundFlow, rows, "uq_fund_flow_key", ["entity_name", "net_inflow", "inflow", "outflow", "pct_chg", "caliber", "source"])
    return n


def run_sectors(ctx: Ctx) -> ModResult:
    notes: list[str] = []
    df = prov.industry_summary()
    with SessionLocal() as s:
        rows = [{"trade_date": ctx.trade_date, "phase": ctx.phase, "sector_type": "industry", "name": r["name"], "pct_chg": clean(r["pct_chg"]), "amount": clean(r["amount"]),
                 "up_count": int(r["up_count"]) if clean(r["up_count"]) is not None else None, "down_count": int(r["down_count"]) if clean(r["down_count"]) is not None else None,
                 "net_inflow": clean(r["net_inflow"]), "leader": r["leader"], "leader_pct": clean(r["leader_pct"]), "source": "ths"} for r in df.to_dict("records")]
        n = upsert(s, SectorDaily, rows, "uq_sector_daily_key", ["pct_chg", "amount", "up_count", "down_count", "net_inflow", "leader", "leader_pct", "source"])
        n += _store_flows(s, ctx, "industry", notes)
        n += _store_flows(s, ctx, "concept", notes)
        _score_and_store(s, ctx)
        st = "partial" if notes else "ok"
        record(s, "sectors", st, f"行业 {len(df)} 个；" + "；".join(notes), n, trade_date=ctx.trade_date, phase=ctx.phase)
        s.commit()
    return ModResult("partial" if notes else "ok", f"板块与资金流 {n} 行（行业 {len(df)} 个）", n, notes)


def _score_and_store(s: Session, ctx: Ctx):
    from app.services import sector_service as sec

    res = sec.score_frame(s, ctx.trade_date, ctx.phase)
    if not res["available"]:
        return
    fr = res["frame"]
    for r in fr.to_dict("records"):
        s.execute(SectorDaily.__table__.update().where(
            SectorDaily.trade_date == ctx.trade_date, SectorDaily.phase == ctx.phase, SectorDaily.sector_type == "industry", SectorDaily.name == r["name"]
        ).values(score=clean(r["score"]), score_detail={"detail": r["detail"], "coverage": r["coverage"]}))


def run_stock_flow(ctx: Ctx) -> ModResult:
    notes = []
    n = 0
    with SessionLocal() as s:
        for w in (1, 3, 5):
            df, e = _try(prov.stock_flow, w)
            if e:
                notes.append(f"个股 {w}日资金流失败：{e}")
                continue
            rows = [{"trade_date": ctx.trade_date, "phase": ctx.phase, "entity_type": "stock", "entity_code": r["code"], "entity_name": r["name"], "window_days": w,
                     "net_inflow": clean(r["net_inflow"]), "inflow": clean(r["inflow"]), "outflow": clean(r["outflow"]), "pct_chg": clean(r["pct_chg"]), "caliber": P.THS_CALIBER, "source": "ths"}
                    for r in df.to_dict("records")]
            n += upsert(s, FundFlow, rows, "uq_fund_flow_key", ["entity_name", "net_inflow", "inflow", "outflow", "pct_chg", "caliber", "source"])
        record(s, "stock_flow", "partial" if notes else "ok", "；".join(notes) or f"{n} 行", n, trade_date=ctx.trade_date, phase=ctx.phase)
        s.commit()
    if n == 0 and notes:
        raise RuntimeError("；".join(notes))
    return ModResult("partial" if notes else "ok", f"个股资金流 {n} 行", n, notes)


# ------------------------------------------------------------------ history (sector index / pools / emotion backfill)
def run_history(ctx: Ctx) -> ModResult:
    notes: list[str] = []
    n = 0
    start = ctx.trade_date - timedelta(days=40)
    with SessionLocal() as s:
        names = s.scalars(select(SectorDaily.name).where(SectorDaily.trade_date == ctx.trade_date, SectorDaily.phase == ctx.phase, SectorDaily.sector_type == "industry")).all()
        latest = dict(s.execute(select(SectorDaily.name, func.max(SectorDaily.trade_date)).where(
            SectorDaily.sector_type == "industry", SectorDaily.phase == "close", SectorDaily.index_close.is_not(None)).group_by(SectorDaily.name)).all())
    need_to = ctx.prev_date if ctx.phase == "intraday" else ctx.trade_date
    todo = [x for x in names if latest.get(x) is None or (need_to and latest[x] < need_to)]
    fails = 0

    def one(name):
        return name, _try(prov.industry_history, name, start, ctx.trade_date)

    with ThreadPoolExecutor(2) as ex:
        results = list(ex.map(one, todo))
    with SessionLocal() as s:
        for name, (df, e) in results:
            if e or df is None or df.empty:
                fails += 1
                continue
            df = df.sort_values("trade_date").reset_index(drop=True)
            df["pct"] = (df["close"] / df["close"].shift(1) - 1) * 100
            rows = []
            for r in df.to_dict("records"):
                td = r["trade_date"]
                if td > ctx.trade_date or (td == ctx.trade_date and ctx.phase != "close") or td not in set(ctx.days):
                    continue
                rows.append({"trade_date": td, "phase": "close", "sector_type": "industry", "name": name, "pct_chg": clean(r["pct"]), "amount": clean(r["amount"]),
                             "index_close": clean(r["close"]), "source": "ths_index"})
            # 收盘阶段当日已有行（来自 summary）只补指数收盘价，不覆盖涨跌幅/成交额
            cur = [r for r in rows if r["trade_date"] == ctx.trade_date and ctx.phase == "close"]
            for r in cur:
                s.execute(SectorDaily.__table__.update().where(SectorDaily.trade_date == r["trade_date"], SectorDaily.phase == "close", SectorDaily.sector_type == "industry",
                                                               SectorDaily.name == name).values(index_close=r["index_close"]))
            rows = [r for r in rows if r["trade_date"] != ctx.trade_date]
            n += upsert(s, SectorDaily, rows, "uq_sector_daily_key", ["pct_chg", "amount", "index_close", "source"])
        if fails:
            notes.append(f"{fails}/{len(todo)} 个板块历史获取失败")
        s.commit()
    # 历史涨跌停池（供应商约保留 30 个交易日）
    with SessionLocal() as s:
        past = [d for d in ctx.days if d < ctx.trade_date][-10:]
        for d in past:
            ok = s.scalar(select(func.count()).select_from(RefreshLog).where(RefreshLog.module == "limit_pools", RefreshLog.trade_date == d, RefreshLog.status == "ok",
                                                                           RefreshLog.ref == "limit_up"))
            if ok:
                continue
            out = fetch_pools(s, d, "close", must_have_limit_up=True)
            if any("失败" in x or "为空" in x for x in out):
                notes.append(f"{d} 涨跌停池：{'、'.join(out)}")
            s.commit()
    # 情绪回算
    with SessionLocal() as s:
        for d in [d for d in ctx.days if d < ctx.trade_date][-10:]:
            emotion_service.compute_for_date(s, d, "close")
        s.commit()
    done_msg = f"板块历史 {len(todo)} 个待更新，写入 {n} 行；已回算近 10 个交易日情绪"
    with SessionLocal() as s:
        record(s, "history", "partial" if notes else "ok", done_msg + ("；" + "；".join(notes) if notes else ""), n, trade_date=ctx.trade_date, phase=ctx.phase)
        s.commit()
    return ModResult("partial" if notes else "ok", done_msg, n, notes)


def run_emotion(ctx: Ctx) -> ModResult:
    with SessionLocal() as s:
        # 先对本日重新打板块分（行业历史就绪后 ret3/ret5 才有值）
        _score_and_store(s, ctx)
        row = emotion_service.compute_for_date(s, ctx.trade_date, ctx.phase)
        record(s, "emotion", "ok" if row.score is not None else "partial", row.components["note"], 1, trade_date=ctx.trade_date, phase=ctx.phase)
        s.commit()
        msg = f"{ctx.trade_date}（{ctx.phase}）情绪 {row.score}，{row.components['note']}" if row.score is not None else f"情绪评分不可用：{row.components['note']}"
        return ModResult("ok" if row.score is not None else "partial", msg, 1)


# ------------------------------------------------------------------ ETF
def run_etf(ctx: Ctx) -> ModResult:
    notes: list[str] = []
    with ThreadPoolExecutor(2) as ex:
        f_spot, f_nav = ex.submit(_try, prov.etf_spot), ex.submit(_try, prov.etf_nav)
    spot, e = f_spot.result()
    if e:
        raise e
    nav, e_nav = f_nav.result()
    if e_nav:
        notes.append(f"ETF 净值失败（净值/折溢价不可用）：{e_nav}")
    d, ph = ctx.trade_date, ctx.phase
    with SessionLocal() as s:
        basics = []
        ftype = {}
        if nav is not None:
            ftype = nav.dropna(subset=["fund_type"]).set_index("code")["fund_type"].to_dict() if "fund_type" in nav.columns else {}
        for r in spot.to_dict("records"):
            c = classify_etf(r["name"])
            basics.append({"code": r["code"], "name": r["name"], "exchange": r["exchange"], "category": c["category"], "direction": c["direction"], "industries": c["industries"],
                           "concepts": c["concepts"], "is_cross_border": c["is_cross_border"], "fund_type": ftype.get(r["code"])})
        _upsert_pk(s, EtfBasic, basics)
        daily = [{"trade_date": d, "phase": ph, "code": r["code"], "price": clean(r["price"]), "prev_close": clean(r["prev_close"]), "pct_chg": clean(r["pct_chg"]),
                  "amount": clean(r["amount"]), "volume": clean(r["volume"]), "source": "sina"} for r in spot.to_dict("records")]
        n = upsert(s, EtfDaily, daily, "uq_etf_daily_key", ["price", "prev_close", "pct_chg", "amount", "volume", "source"])
        if nav is not None:
            navrows = [{"code": r["code"], "nav_date": r["nav_date"], "unit_nav": float(r["unit_nav"]), "accum_nav": clean(r["accum_nav"]), "source": "eastmoney"} for r in nav.to_dict("records")]
            n += upsert(s, EtfNav, navrows, "uq_etf_nav_key", ["unit_nav", "accum_nav", "source"])
            latest = nav.sort_values("nav_date").groupby("code").tail(1).set_index("code")
            # 折溢价必须用「净值日期当天」的收盘价，而不是今天的价格（否则会把当日涨跌误算成溢价）。
            nds = {x for x in latest["nav_date"]}
            px_at = {(c, dd): float(p) for c, dd, p in s.execute(select(EtfDaily.code, EtfDaily.trade_date, EtfDaily.price).where(
                EtfDaily.trade_date.in_(nds), EtfDaily.phase == "close", EtfDaily.price.is_not(None)))}
            prem = []
            for code, lr in latest.iterrows():
                nd, unav = lr["nav_date"], float(lr["unit_nav"])
                px = px_at.get((code, nd))
                if px:
                    p, srcname = etf_ind.premium_pct(px, unav), "etf_daily(净值日收盘价)/eastmoney净值"
                else:
                    vd = etf_ind.premium_from_vendor_discount(clean(lr.get("vendor_discount_pct")))
                    if vd is None:
                        continue
                    p, px, srcname = vd, clean(lr.get("vendor_price")), "eastmoney供应商折价率(取反)"
                prem.append({"trade_date": d, "phase": ph, "code": code, "price": px, "nav": unav, "nav_date": nd, "premium_pct": p, "source": srcname})
            n += upsert(s, EtfPremium, prem, "uq_etf_premium_key", ["price", "nav", "nav_date", "premium_pct", "source"])
        record(s, "etf", "partial" if notes else "ok", f"ETF {len(spot)} 只；" + "；".join(notes), n, trade_date=d, phase=ph)
        s.commit()
    return ModResult("partial" if notes else "ok", f"ETF 行情/净值/折溢价 {len(spot)} 只（{d}，{ph}）", n, notes)


def run_etf_shares(ctx: Ctx) -> ModResult:
    notes: list[str] = []
    n = 0
    cands = [d for d in ctx.days if d <= ctx.trade_date][-21:]
    with SessionLocal() as s:
        have = {d for d in s.scalars(select(EtfShareHistory.disclosure_date).where(EtfShareHistory.source.like("sse%")).distinct()).all()}
    todo = [d for d in cands if d not in have]
    with ThreadPoolExecutor(3) as ex:
        res = list(ex.map(lambda d: (d, _try(prov.etf_shares_sse, d)), todo))
    with SessionLocal() as s:
        for d, (df, e) in res:
            if e:
                notes.append(f"上交所 {d} 份额失败：{e}")
                continue
            if df.empty:
                continue  # 该日尚未披露
            rows = [{"code": r["code"], "disclosure_date": d, "shares": float(r["shares"]), "source": "sse"} for r in df.to_dict("records")]
            n += upsert(s, EtfShareHistory, rows, "uq_etf_share_key", ["shares", "source"])
        sz, e = _try(prov.etf_shares_szse)
        if e:
            notes.append(f"深交所份额失败（偶发 SSL 问题，下次刷新重试）：{e}")
        else:
            assumed = ctx.prev_date or ctx.trade_date
            rows = [{"code": r["code"], "disclosure_date": assumed, "shares": float(r["shares"]), "source": "szse(披露日期推定为T-1)"} for r in sz.to_dict("records")]
            n += upsert(s, EtfShareHistory, rows, "uq_etf_share_key", ["shares", "source"])
            notes.append(f"深交所列表未标注统计日期，按 T-1（{assumed}）记录；深市份额历史需逐日累积")
        got = s.scalar(select(func.count(func.distinct(EtfShareHistory.disclosure_date))))
        record(s, "etf_shares", "partial" if any("失败" in x for x in notes) else "ok", f"份额 {n} 行，库内披露日 {got} 个；" + "；".join(notes), n, trade_date=ctx.trade_date, phase=ctx.phase)
        s.commit()
    return ModResult("partial" if any("失败" in x for x in notes) else "ok", f"ETF 份额 {n} 行；披露日 {got} 个", n, notes)


def run_etf_history(ctx: Ctx) -> ModResult:
    notes: list[str] = []
    with SessionLocal() as s:
        top = s.execute(select(EtfDaily.code).where(EtfDaily.trade_date == ctx.trade_date, EtfDaily.phase == ctx.phase).order_by(EtfDaily.amount.desc().nullslast()).limit(80)).scalars().all()
        extra = set(s.scalars(select(EtfWatchlist.code)).all()) | set(s.scalars(select(EtfPortfolio.code)).all())
        codes = list(dict.fromkeys([*top, *extra]))
        cnt = dict(s.execute(select(EtfDaily.code, func.count()).where(EtfDaily.phase == "close", EtfDaily.trade_date < ctx.trade_date).group_by(EtfDaily.code)).all())
        ex_map = dict(s.execute(select(EtfBasic.code, EtfBasic.exchange)).all())
    todo = [c for c in codes if cnt.get(c, 0) < 25 and c in ex_map]
    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda c: (c, _try(prov.etf_history, c, ex_map[c])), todo))
    n, fails = 0, 0
    with SessionLocal() as s:
        for c, (df, e) in res:
            if e or df is None:
                fails += 1
                continue
            df = df.sort_values("trade_date").reset_index(drop=True)
            df["prev"] = df["close"].shift(1)
            df = df[df["trade_date"].isin(set(ctx.days)) & (df["trade_date"] < ctx.trade_date) & (df["trade_date"] >= ctx.trade_date - timedelta(days=60))]
            rows = [{"trade_date": r["trade_date"], "phase": "close", "code": c, "price": clean(r["close"]), "prev_close": clean(r["prev"]),
                     "pct_chg": clean((r["close"] / r["prev"] - 1) * 100) if clean(r["prev"]) else None, "amount": clean(r["amount"]), "volume": clean(r["volume"]), "source": "sina_hist"}
                    for r in df.to_dict("records")]
            n += upsert(s, EtfDaily, rows, "uq_etf_daily_key", ["price", "prev_close", "pct_chg", "amount", "volume", "source"])
        if fails:
            notes.append(f"{fails}/{len(todo)} 只 ETF 历史失败")
        record(s, "etf_history", "partial" if notes else "ok", f"{len(todo)} 只待补，写入 {n} 行；" + "；".join(notes), n, trade_date=ctx.trade_date, phase=ctx.phase)
        s.commit()
    return ModResult("partial" if notes else "ok", f"ETF 日线历史：{len(todo)} 只待补，写入 {n} 行", n, notes)


def run_etf_analytics(ctx: Ctx) -> ModResult:
    d, ph = ctx.trade_date, ctx.phase
    with SessionLocal() as s:
        today = {r.code: r for r in s.scalars(select(EtfDaily).where(EtfDaily.trade_date == d, EtfDaily.phase == ph)).all()}
        hist_rows = s.execute(select(EtfDaily.code, EtfDaily.trade_date, EtfDaily.amount).where(EtfDaily.phase == "close", EtfDaily.trade_date < d, EtfDaily.trade_date >= d - timedelta(days=45))).all()
        hist: dict[str, list] = {}
        for c, td, a in sorted(hist_rows, key=lambda x: x[1]):
            if a is not None:
                hist.setdefault(c, []).append(float(a))
        sh: dict[str, dict[date, float]] = {}
        for c, dd, v in s.execute(select(EtfShareHistory.code, EtfShareHistory.disclosure_date, EtfShareHistory.shares)):
            sh.setdefault(c, {})[dd] = float(v)
        navs: dict[str, list[tuple[date, float]]] = {}
        for c, nd, v in s.execute(select(EtfNav.code, EtfNav.nav_date, EtfNav.unit_nav).order_by(EtfNav.nav_date)):
            navs.setdefault(c, []).append((nd, float(v)))
        rows = []
        for code, t in today.items():
            amt = float(t.amount) if t.amount is not None else None
            lastnav = navs.get(code, [])
            for w in (1, 3, 5, 20):
                ac = None
                if ph == "close" and amt is not None:
                    h = hist.get(code, [])
                    if len(h) >= w:
                        base = sum(h[-w:]) / w
                        ac = (amt / base - 1) * 100 if base else None
                sc = etf_ind.share_change(sh.get(code, {}), w) if w > 1 else None
                nc = None
                if w > 1 and len(lastnav) >= w + 1:
                    nc = etf_ind.pct_change(lastnav[-1][1], lastnav[-1 - w][1])
                est = None
                if sc and lastnav:
                    est = sc["delta"] * lastnav[-1][1]
                if ac is None and sc is None and nc is None:
                    continue
                rows.append({"trade_date": d, "code": code, "window_days": w, "amount_change_pct": ac, "share_change_pct": sc["pct"] if sc else None, "nav_change_pct": nc,
                             "est_net_creation": est, "share_from_date": sc["from"] if sc else None, "share_to_date": sc["to"] if sc else None, "method": "share_x_nav"})
        s.execute(delete(EtfFlowEstimate).where(EtfFlowEstimate.trade_date == d))
        n = upsert(s, EtfFlowEstimate, rows, "uq_etf_flow_key", ["amount_change_pct", "share_change_pct", "nav_change_pct", "est_net_creation", "share_from_date", "share_to_date", "method"])
        # 份额估算规模
        record(s, "etf_analytics", "ok", f"{n} 条估算", n, trade_date=d, phase=ph)
        s.commit()
    return ModResult("ok", f"ETF 变化与申赎估算 {n} 条（成交额变化/份额变化/净值变化分列）", n)


MODULES = {
    "market": run_market, "limit_pools": run_limit_pools, "sectors": run_sectors, "stock_flow": run_stock_flow, "history": run_history, "emotion": run_emotion,
    "etf": run_etf, "etf_shares": run_etf_shares, "etf_history": run_etf_history, "etf_analytics": run_etf_analytics,
}
