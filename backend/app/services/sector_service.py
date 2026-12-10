from __future__ import annotations

from datetime import date

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.indicators import sector_strength as ss
from app.models import AppConfig, SectorDaily


def pick_phase(session: Session, model, d: date, extra=()) -> str | None:
    """同一交易日优先 close，其次 intraday。"""
    phases = set(session.scalars(select(model.phase).where(model.trade_date == d, *extra).distinct()).all())
    return "close" if "close" in phases else ("intraday" if "intraday" in phases else None)


def get_weights(session: Session) -> dict:
    row = session.get(AppConfig, "sector_weights")
    return row.value if row else dict(ss.DEFAULT_WEIGHTS)


def history_frame(session: Session, d: date, sector_type="industry", days=12) -> pd.DataFrame:
    """严格早于 d 的收盘历史：columns trade_date, name, index_close, amount。"""
    rows = session.execute(
        select(SectorDaily.trade_date, SectorDaily.name, SectorDaily.index_close, SectorDaily.amount)
        .where(SectorDaily.sector_type == sector_type, SectorDaily.phase == "close", SectorDaily.trade_date < d, SectorDaily.index_close.is_not(None))
        .order_by(SectorDaily.trade_date.desc()).limit(days * 120)
    ).all()
    df = pd.DataFrame(rows, columns=["trade_date", "name", "index_close", "amount"])
    if df.empty:
        return df
    for c in ("index_close", "amount"):
        df[c] = df[c].astype(float)
    keep = sorted(df["trade_date"].unique())[-days:]
    return df[df["trade_date"].isin(keep)].sort_values(["name", "trade_date"])


def build_sector_frame(session: Session, d: date, phase: str, sector_type="industry") -> tuple[pd.DataFrame, pd.Series | None, dict]:
    rows = session.scalars(select(SectorDaily).where(SectorDaily.trade_date == d, SectorDaily.phase == phase, SectorDaily.sector_type == sector_type)).all()
    meta = {"history_days": 0}
    if not rows:
        return pd.DataFrame(), None, meta
    cur = pd.DataFrame([{"name": r.name, "pct_chg": _f(r.pct_chg), "amount": _f(r.amount), "net_inflow": _f(r.net_inflow),
                         "up": r.up_count, "down": r.down_count} for r in rows])
    cur["up_ratio"] = cur["up"] / (cur["up"] + cur["down"]).replace(0, float("nan"))
    hist = history_frame(session, d, sector_type)
    meta["history_days"] = int(hist["trade_date"].nunique()) if not hist.empty else 0
    ret3, ret5, prev5, share_prev = {}, {}, {}, {}
    if not hist.empty:
        tot = hist.groupby("trade_date")["amount"].transform("sum")
        hist = hist.assign(share=hist["amount"] / tot)
        for name, g in hist.groupby("name"):
            c = g["index_close"].tolist()
            pct = cur.loc[cur["name"] == name, "pct_chg"]
            if len(c) >= 1 and len(pct) and pd.notna(pct.iloc[0]):
                now = c[-1] * (1 + pct.iloc[0] / 100)
                if len(c) >= 3:
                    ret3[name] = (now / c[-3] - 1) * 100
                if len(c) >= 5:
                    ret5[name] = (now / c[-5] - 1) * 100
            if len(c) >= 6:
                prev5[name] = (c[-1] / c[-6] - 1) * 100
            sh = g["share"].tolist()[-5:]
            if len(sh) >= 3:
                share_prev[name] = sum(sh) / len(sh)
    tot_now = cur["amount"].sum()
    cur["share_now"] = cur["amount"] / tot_now if tot_now else float("nan")
    cur["share_change"] = [
        (cur.at[i, "share_now"] / share_prev[n] - 1) if n in share_prev and share_prev[n] else float("nan") for i, n in cur["name"].items()
    ]
    cur["ret3"] = cur["name"].map(ret3)
    cur["ret5"] = cur["name"].map(ret5)
    return cur, (pd.Series(prev5) if prev5 else None), meta


def score_frame(session: Session, d: date, phase: str, sector_type="industry") -> dict:
    cur, prev5, meta = build_sector_frame(session, d, phase, sector_type)
    if cur.empty:
        return {"available": False, "reason": "该日期无行业板块数据", "rows": []}
    scored = ss.score_frame(cur, get_weights(session))
    trend = ss.classify_trend(scored, prev5)
    return {"available": True, "frame": scored, "trend": trend, "meta": meta}


def _f(v):
    return None if v is None else float(v)
