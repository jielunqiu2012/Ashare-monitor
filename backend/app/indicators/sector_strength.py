"""板块强度评分：涨幅25 / 成交额及占比变化25 / 资金流向20 / 上涨家数比例15 / 3日5日持续性15。
各因子在同类板块中取分位排名；缺因子按该板块有效权重归一化并给覆盖率。资金流为供应商口径。"""

from __future__ import annotations

import pandas as pd

DEFAULT_WEIGHTS = {"pct_chg": 0.25, "turnover_and_share_change": 0.25, "fund_flow": 0.20, "up_ratio": 0.15, "persistence_3d_5d": 0.15}
FACTOR_NAMES = {
    "pct_chg": "板块涨幅",
    "turnover_and_share_change": "成交额及占比变化",
    "fund_flow": "资金流向(供应商口径)",
    "up_ratio": "上涨家数比例",
    "persistence_3d_5d": "3日及5日持续性",
}
FORMULAS = {
    "pct_chg": "当日涨幅在全部同类板块中的分位排名 × 100",
    "turnover_and_share_change": "成交额占全部板块成交额比例，相对近 5 个交易日平均占比的变化率，取分位排名 × 100（以占比口径近似，避免盘中与全天成交额比较）",
    "fund_flow": "供应商净流入额的分位排名 × 100",
    "up_ratio": "上涨家数 /（上涨+下跌）的分位排名 × 100",
    "persistence_3d_5d": "3 日累计涨幅分位与 5 日累计涨幅分位的平均 × 100",
}


def _rank(s: pd.Series) -> pd.Series:
    return s.rank(pct=True, method="average") * 100


def score_frame(df: pd.DataFrame, weights: dict | None = None) -> pd.DataFrame:
    """df 列：name, pct_chg, share_change(占比变化率), net_inflow, up_ratio, ret3, ret5 (可含 NaN)。
    返回增加 score / coverage / detail 列。"""
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    out = df.copy()
    fac = pd.DataFrame(index=out.index)
    fac["pct_chg"] = _rank(out["pct_chg"])
    fac["turnover_and_share_change"] = _rank(out["share_change"])
    fac["fund_flow"] = _rank(out["net_inflow"])
    fac["up_ratio"] = _rank(out["up_ratio"])
    p3, p5 = _rank(out["ret3"]), _rank(out["ret5"])
    fac["persistence_3d_5d"] = pd.concat([p3, p5], axis=1).mean(axis=1, skipna=False)
    scores, covs, details = [], [], []
    for i in out.index:
        num = den = 0.0
        det = {}
        for k, wt in w.items():
            v = fac.at[i, k]
            ok = pd.notna(v)
            det[k] = {"name": FACTOR_NAMES[k], "weight": wt, "value": None if not ok else round(float(v), 1), "available": bool(ok)}
            if ok:
                num += wt * v
                den += wt
        tot = sum(w.values())
        scores.append(round(num / den, 1) if den else None)
        covs.append(round(den / tot, 2))
        details.append(det)
    out["score"], out["coverage"], out["detail"] = scores, covs, details
    return out


def classify_trend(scored: pd.DataFrame, prev_ret5: pd.Series | None, top_n: int = 10) -> dict:
    """新晋强势：今日评分前 top_n 且「不含今日的前 5 日累计涨幅」排名不在前 30%。
    退潮：前 5 日涨幅排名前 15% 但今日涨幅处于后 40%。历史不足返回 available=False。"""
    if prev_ret5 is None or prev_ret5.dropna().empty:
        return {"available": False, "reason": "板块历史不足 6 个交易日，无法判断新晋强势/退潮", "emerging": [], "fading": []}
    d = scored.set_index("name")
    pr = prev_ret5.reindex(d.index)
    prank = pr.rank(pct=True, ascending=False)  # 1=最强
    top = d.sort_values("score", ascending=False).head(top_n)
    emerging = [n for n in top.index if pd.notna(prank.get(n)) and prank[n] > 0.30]
    today_rank = d["pct_chg"].rank(pct=True, ascending=False)
    fading = [n for n in d.index if pd.notna(prank.get(n)) and prank[n] <= 0.15 and today_rank[n] >= 0.60]
    return {"available": True, "emerging": emerging, "fading": fading}
