from datetime import date, datetime

import pytest

from app.domain import trading_rules as r
from app.domain.market_clock import SHANGHAI, market_state, trading_minutes_elapsed

DAYS = [date(2026, 12, 3), date(2026, 12, 4), date(2026, 12, 7)]


@pytest.mark.parametrize("code,name,pct", [("600519", "贵州茅台", 10), ("600000", "ST浦发", 5), ("300750", "宁德时代", 20), ("688981", "中芯国际", 20), ("920000", "安徽凤凰", 30), ("000001", "平安银行", 10)])
def test_limit_pct(code, name, pct):
    assert r.limit_pct(code, name) == pct


def test_limit_state_uses_price_not_pct():
    assert r.limit_state(11.0, 10.0, "600000", "浦发银行") == "limit_up"
    assert r.limit_state(10.99, 10.0, "600000", "浦发银行") is None
    assert r.limit_state(9.0, 10.0, "600000", "浦发银行") == "limit_down"
    assert r.limit_prices(10.05, "600000", "x") == (11.06, 9.05)  # 四舍五入到分


def test_codes():
    assert r.is_a_share_code("600519") and r.is_a_share_code("920000") and not r.is_a_share_code("399001") and not r.is_a_share_code("abc123")
    assert r.board_of("688001") == "科创板" and r.board_of("300001") == "创业板" and r.board_of("920001") == "北交所"
    assert r.is_st("*ST平安") and r.is_delisting("某某退")


def at(y, m, d, h, mi):
    return datetime(y, m, d, h, mi, tzinfo=SHANGHAI)


@pytest.mark.parametrize("t,state", [((2026, 12, 4, 9, 0), "pre_open"), ((2026, 12, 4, 10, 0), "morning"), ((2026, 12, 4, 12, 0), "lunch"), ((2026, 12, 4, 14, 0), "afternoon"),
                                     ((2026, 12, 4, 15, 30), "closed"), ((2026, 12, 5, 10, 0), "non_trading_day")])
def test_market_state(t, state):
    assert market_state(at(*t), DAYS).state == state


def test_non_trading_day_shows_last_trade_date_and_preopen_shows_previous():
    assert market_state(at(2026, 12, 6, 10, 0), DAYS).last_trade_date == date(2026, 12, 4)
    assert market_state(at(2026, 12, 7, 9, 0), DAYS).last_trade_date == date(2026, 12, 4)


def test_trading_minutes():
    assert trading_minutes_elapsed(9 * 60 + 30) == 0 and trading_minutes_elapsed(11 * 60 + 30) == 120 and trading_minutes_elapsed(13 * 60) == 120 and trading_minutes_elapsed(15 * 60) == 240
