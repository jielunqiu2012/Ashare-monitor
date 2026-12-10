"""成交额同刻对比：盘中只与前一交易日同一时刻的累计值比较，绝不与全天值比较。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass
class SameTime:
    minute: int
    today_cum: float
    prev_cum: float
    ratio: float
    change_pct: float
    label: str


def fmt_minute(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def same_time_compare(today_bars: dict[int, float], prev_bars: dict[int, float], today: date, prev: date) -> SameTime | None:
    """bars: {minute_of_day(K线结束时刻): 当日累计成交额}。
    取今日最新一根 K 线时刻 m，找前一交易日在同一 m 的累计值；前日无该时刻则不比较（返回 None）。"""
    if not today_bars or not prev_bars:
        return None
    m = max(today_bars)
    if m not in prev_bars:
        return None
    t, p = today_bars[m], prev_bars[m]
    if not p:
        return None
    return SameTime(m, t, p, t / p, (t / p - 1) * 100, f"{today} {fmt_minute(m)} 累计 vs {prev} 同刻累计")
