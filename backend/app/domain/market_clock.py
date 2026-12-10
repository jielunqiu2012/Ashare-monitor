"""交易时段判断。纯函数，时区固定 Asia/Shanghai。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")


def now_cn() -> datetime:
    return datetime.now(SHANGHAI)


@dataclass(frozen=True)
class MarketState:
    state: str  # non_trading_day / pre_open / morning / lunch / afternoon / closed
    label: str
    today_is_trading_day: bool
    last_trade_date: date | None
    explanation: str


_LABELS = {
    "non_trading_day": "非交易日",
    "pre_open": "盘前",
    "morning": "上午交易中",
    "lunch": "午间休市",
    "afternoon": "下午交易中",
    "closed": "已收盘",
}


def market_state(now: datetime, trade_dates: list[date]) -> MarketState:
    """trade_dates: 已知的交易日列表（升序）。"""
    now = now.astimezone(SHANGHAI)
    today = now.date()
    ds = set(trade_dates)
    is_td = today in ds
    past = [d for d in trade_dates if d <= today]
    if is_td:
        t = now.time()
        if t < time(9, 15):
            st = "pre_open"
        elif t < time(11, 30):
            st = "morning" if t >= time(9, 30) else "pre_open"
        elif t < time(13, 0):
            st = "lunch"
        elif t < time(15, 0):
            st = "afternoon"
        else:
            st = "closed"
    else:
        st = "non_trading_day"
    last = None
    if st in ("pre_open",):
        last = max((d for d in past if d < today), default=None)
    else:
        last = max(past, default=None)
    expl = {
        "non_trading_day": "今日非交易日，显示最近一个交易日数据",
        "pre_open": "盘前，显示上一交易日数据",
        "morning": "盘中数据，为截至刷新时刻的累计值",
        "lunch": "午间休市，数据为上午收盘累计值",
        "afternoon": "盘中数据，为截至刷新时刻的累计值",
        "closed": "已收盘",
    }[st]
    return MarketState(st, _LABELS[st], is_td, last, expl)


def minute_of_day(dt: datetime) -> int:
    dt = dt.astimezone(SHANGHAI)
    return dt.hour * 60 + dt.minute


def trading_minutes_elapsed(m: int) -> int:
    """A股当日已交易分钟数（9:30-11:30, 13:00-15:00）。"""
    m = max(0, m)
    morning = max(0, min(m, 690) - 570)
    afternoon = max(0, min(m, 900) - 780)
    return morning + afternoon


def previous_trade_date(d: date, trade_dates: list[date]) -> date | None:
    return max((x for x in trade_dates if x < d), default=None)


def trade_date_n_back(d: date, trade_dates: list[date], n: int) -> date | None:
    prev = sorted(x for x in trade_dates if x < d)
    return prev[-n] if len(prev) >= n else None


__all__ = ["SHANGHAI", "now_cn", "MarketState", "market_state", "minute_of_day", "trading_minutes_elapsed", "previous_trade_date", "trade_date_n_back", "timedelta"]
