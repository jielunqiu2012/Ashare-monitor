from datetime import date

import pandas as pd
import pytest

from app.indicators import emotion as em
from app.indicators import etf as ei
from app.indicators import sector_strength as ss
from app.indicators.liquidity import same_time_compare
from app.indicators.portfolio import value_positions

FULL = {
    "advance_decline_ratio": {"up": 4000, "down": 1000}, "limit_up_down": {"limit_up": 80, "limit_down": 0},
    "streak_height_promotion": {"max_streak": 7, "promotion_rate": 0.5}, "broken_board_rate": {"broken": 0, "limit_up": 80},
    "turnover_change": {"ratio": 1.3}, "mainline_persistence": {"persist": 5, "top_n": 5},
}


def test_emotion_weights_sum_and_full_marks():
    assert sum(em.DEFAULT_WEIGHTS.values()) == 100
    r = em.compute(FULL)
    assert r.score == 100 and r.level == "极度活跃" and r.coverage == 1


def test_missing_component_is_not_scored_zero_and_coverage_reported():
    inp = {**FULL, "advance_decline_ratio": None, "mainline_persistence": None}
    r = em.compute(inp)
    assert r.score == 100  # 其余分项满分 → 归一化后仍是 100，而不是被缺失项拉低
    assert r.coverage == pytest.approx(0.65)
    miss = [c for c in r.components if not c["available"]]
    assert {c["key"] for c in miss} == {"advance_decline_ratio", "mainline_persistence"} and all(c["missing_reason"] for c in miss)


def test_all_missing_gives_no_score():
    r = em.compute({k: None for k in em.DEFAULT_WEIGHTS})
    assert r.score is None and r.coverage == 0 and r.low_coverage


def test_emotion_levels_boundaries():
    assert [em.level_of(x) for x in (0, 19.9, 20, 39.9, 40, 59.9, 60, 79.9, 80, 100)] == ["恐慌退潮", "恐慌退潮", "偏弱", "偏弱", "震荡分化", "震荡分化", "偏强", "偏强", "极度活跃", "极度活跃"]


def test_promotion_missing_falls_back_to_height_only():
    r = em.compute({**{k: None for k in em.DEFAULT_WEIGHTS}, "streak_height_promotion": {"max_streak": 7, "promotion_rate": None}})
    c = r.components[2]
    assert c["available"] and "晋级率缺失" in c["raw"]["note"]


def test_same_time_compare_never_uses_full_day_value():
    today = {575: 1e9, 580: 2e9}
    prev = {575: 1.2e9, 580: 2.5e9, 900: 1.4e10}
    c = same_time_compare(today, prev, date(2026, 12, 4), date(2026, 12, 3))
    assert c.minute == 580 and c.prev_cum == 2.5e9 and c.ratio == pytest.approx(0.8)
    assert same_time_compare({585: 3e9}, {575: 1e9, 580: 2e9}, date(2026, 12, 4), date(2026, 12, 3)) is None  # 前日无同刻数据 → 不比较


def test_sector_scoring_renormalizes_and_reports_coverage():
    df = pd.DataFrame({"name": ["A", "B", "C"], "pct_chg": [3, 2, 1], "share_change": [0.3, 0.2, 0.1], "net_inflow": [3, 2, None], "up_ratio": [0.9, 0.7, 0.5],
                       "ret3": [3, 2, 1], "ret5": [None, None, None]})
    out = ss.score_frame(df)
    assert out.loc[0, "score"] > out.loc[1, "score"] > out.loc[2, "score"]
    assert out.loc[2, "coverage"] < 1 and out.loc[0, "coverage"] < 1  # ret5 全缺 → 持续性因子缺失
    assert not out.loc[2, "detail"]["fund_flow"]["available"]


def test_trend_unavailable_without_history():
    df = ss.score_frame(pd.DataFrame({"name": ["A"], "pct_chg": [1], "share_change": [0], "net_inflow": [1], "up_ratio": [0.5], "ret3": [1], "ret5": [1]}))
    assert ss.classify_trend(df, None)["available"] is False


def test_etf_premium_sign_and_vendor_discount():
    assert ei.premium_pct(1.05, 1.0) == pytest.approx(5.0)
    assert ei.premium_from_vendor_discount(-0.07) == pytest.approx(0.07)  # 供应商折价率负数 = 溢价
    assert ei.premium_alert(1.2, False) == "warn" and ei.premium_alert(2.5, False) == "high" and ei.premium_alert(2.5, True) is None and ei.premium_alert(3.5, True) == "warn"


def test_share_change_uses_disclosure_dates_and_needs_enough_history():
    sh = {date(2026, 12, d): 100.0 + d for d in (1, 2, 3, 4)}
    r = ei.share_change(sh, 3)
    assert r["from"] == date(2026, 12, 1) and r["to"] == date(2026, 12, 4) and r["delta"] == 3
    assert ei.share_change(sh, 5) is None


def test_linkage_signals():
    s = ei.linkage_signals(2.0, -0.5, 0.4, 80, -1)
    codes = {x["code"] for x in s}
    assert {"etf_strong_sector_divergent", "amount_surge", "etf_sector_gap"} <= codes
    assert "不等于净流入" in [x for x in s if x["code"] == "amount_surge"][0]["text"]
    assert [x for x in ei.linkage_signals(0, 0, 0.5, 80, None) if x["code"] == "amount_surge"][0]["text"].startswith("成交额明显放大，但份额变化数据不足")


def test_portfolio_unvalued_not_priced_at_cost():
    res = value_positions([{"code": "A", "quantity": 100, "cost_price": 10, "industry": "x"}, {"code": "B", "quantity": 100, "cost_price": 10}], {"A": 12.0, "B": None})
    s = res["summary"]
    assert s["unvalued_count"] == 1 and s["total_market_value"] == 1200 and s["total_pnl"] == 200
    assert [p for p in res["positions"] if p["code"] == "B"][0]["market_value"] is None
