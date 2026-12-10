from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.providers import parsers as P
from app.providers.base import SchemaError


def test_money_and_pct_strings():
    assert P.parse_money_str("5.99亿") == pytest.approx(5.99e8) and P.parse_money_str("-244.21万") == pytest.approx(-2.4421e6)
    assert np.isnan(P.parse_money_str("--")) and P.parse_pct_str("23.96%") == pytest.approx(23.96) and np.isnan(P.parse_pct_str(None))


def test_missing_columns_raise_schema_error():
    with pytest.raises(SchemaError) as e:
        P.parse_spot_sina(pd.DataFrame({"代码": ["sh600000"]}))
    assert "最新价" in str(e.value)


def test_spot_sina_filters_non_a_and_flags_suspended():
    raw = pd.DataFrame({"代码": ["sh600000", "sh510300", "bj920000"], "名称": ["浦发", "上证指数", "安徽凤凰"], "最新价": [10.0, 3000.0, 0.0], "涨跌幅": [1.0, 0.1, 0.0],
                        "昨收": [9.9, 2990.0, 9.6], "今开": [9.9, 2990, 0.0], "成交量": [100.0, 1.0, 0.0], "成交额": [1e3, 1e3, 0.0], "时间戳": ["14:00:00"] * 3})
    df = P.parse_spot_sina(raw)
    assert list(df["code"]) == ["600000", "920000"] and list(df["is_suspended"]) == [False, True]


def test_sse_shares_reject_stale_disclosure_date():
    raw = pd.DataFrame({"基金代码": ["510300"], "基金简称": ["沪深300"], "统计日期": ["2025-01-15"], "基金份额": [1.0]})
    assert P.parse_etf_shares_sse(raw, date(2026, 12, 2)).empty
    raw["统计日期"] = "2026-12-02"
    assert list(P.parse_etf_shares_sse(raw, date(2026, 12, 2))["code"]) == ["510300"]


def test_nav_dates_come_from_column_names():
    raw = pd.DataFrame({"基金代码": ["510300"], "基金简称": ["x"], "类型": ["指数"], "市价": [4.15], "2026-12-02-单位净值": [4.15], "2026-12-02-累计净值": [1.2],
                        "2026-12-01-单位净值": [4.1], "2026-12-01-累计净值": [1.1], "折价率": ["-0.07%"]})
    out = P.parse_etf_nav_em(raw)
    assert out.attrs["latest_nav_date"] == date(2026, 12, 2) and set(out["nav_date"]) == {date(2026, 12, 2), date(2026, 12, 1)}
    with pytest.raises(SchemaError):
        P.parse_etf_nav_em(raw.drop(columns=["2026-12-02-单位净值", "2026-12-01-单位净值"]))


def test_ths_flow_units_and_pct_column_variants():
    raw = pd.DataFrame({"行业": ["半导体"], "行业-涨跌幅": ["1.5%"], "流入资金": [10.0], "流出资金": [8.0], "净额": [2.0]})
    df = P.parse_ths_group_flow(raw, "industry")
    assert df.loc[0, "net_inflow"] == pytest.approx(2e8) and df.loc[0, "pct_chg"] == 1.5
    raw2 = raw.rename(columns={"行业-涨跌幅": "阶段涨跌幅"})
    assert P.parse_ths_group_flow(raw2, "industry").loc[0, "pct_chg"] == 1.5


def test_index_minute_uses_bar_end_and_cumulates():
    raw = pd.DataFrame({"day": ["2026-12-02 09:35:00", "2026-12-02 09:40:00", "2026-12-03 09:35:00"], "close": [1, 2, 3], "amount": [10.0, 20.0, 5.0]})
    df = P.parse_index_minute_sina(raw)
    assert list(df["minute_of_day"]) == [575, 580, 575] and list(df["amount_cum"]) == [10, 30, 5]


def test_empty_pool_is_valid_but_missing_columns_fail():
    assert P.parse_pool(pd.DataFrame(), "limit_down").empty
    with pytest.raises(SchemaError):
        P.parse_pool(pd.DataFrame({"代码": ["1"]}), "limit_up")
