"""ETF 指标：折溢价、份额变化、联动信号。纯函数。"""

from __future__ import annotations

from datetime import date

from app.indicators.common import is_missing


def premium_pct(price: float | None, nav: float | None) -> float | None:
    """溢价率 = (市价-净值)/净值*100，正数为溢价。"""
    if is_missing(price) or is_missing(nav) or not nav:
        return None
    return (price - nav) / nav * 100


def premium_from_vendor_discount(discount_pct: float | None) -> float | None:
    """供应商「折价率」=(净值-市价)/净值，正数表示折价；统一取反为溢价率。"""
    return None if is_missing(discount_pct) else -float(discount_pct)


def premium_alert(premium: float | None, is_cross_border: bool, domestic: float = 1.0, cross: float = 3.0) -> str | None:
    if premium is None:
        return None
    thr = cross if is_cross_border else domestic
    a = abs(premium)
    if a >= 2 * thr:
        return "high"
    if a >= thr:
        return "warn"
    return None


def pct_change(new: float | None, old: float | None) -> float | None:
    if is_missing(new) or is_missing(old) or not old:
        return None
    return (new / old - 1) * 100


def share_change(shares: dict[date, float], n: int) -> dict | None:
    """按已披露日序列取最近一个披露日与其前第 n 个披露日比较（披露日=交易日序列，不是自然日）。"""
    ds = sorted(shares)
    if len(ds) < n + 1:
        return None
    to, frm = ds[-1], ds[-1 - n]
    return {"from": frm, "to": to, "pct": pct_change(shares[to], shares[frm]), "delta": shares[to] - shares[frm]}


def linkage_signals(etf_pct, sector_pct, sector_up_ratio, amount_change_d1, share_change_pct_3) -> list[dict]:
    sig = []
    if etf_pct is not None and etf_pct >= 1.0 and sector_up_ratio is not None and sector_up_ratio < 0.55:
        sig.append({"code": "etf_strong_sector_divergent", "level": "warn",
                    "text": f"ETF 上涨 {etf_pct:.2f}%，但对应行业仅 {sector_up_ratio * 100:.0f}% 的个股上涨，行业内部分化，ETF 走强可能由少数权重股驱动。"})
    if etf_pct is not None and etf_pct <= -1.0 and sector_up_ratio is not None and sector_up_ratio > 0.5:
        sig.append({"code": "etf_weak_sector_resilient", "level": "info",
                    "text": f"ETF 下跌 {abs(etf_pct):.2f}%，但对应行业多数个股上涨（{sector_up_ratio * 100:.0f}%），可能由权重股拖累。"})
    if amount_change_d1 is not None and amount_change_d1 >= 50:
        if share_change_pct_3 is None:
            txt = "成交额明显放大，但份额变化数据不足，不能据此判定资金净流入。"
        elif share_change_pct_3 <= 0:
            txt = "成交额放大，但近 3 个披露日份额并未增加，成交放大不等于净流入。"
        else:
            txt = "成交额放大且份额同步增长，申购迹象较强（份额为交易所披露数据，存在 T+1 滞后）。"
        sig.append({"code": "amount_surge", "level": "info", "text": txt})
    if sector_pct is not None and etf_pct is not None and abs(etf_pct - sector_pct) >= 2.0:
        sig.append({"code": "etf_sector_gap", "level": "info",
                    "text": f"ETF 涨幅 {etf_pct:.2f}% 与行业指数涨幅 {sector_pct:.2f}% 相差较大，二者跟踪标的或成分可能不同。"})
    return sig
