from datetime import date

from sqlalchemy import inspect, select, text

from app.models import EmotionDaily, EtfCategory, LimitUpDaily, MarketDaily, MarketSnapshot, RefreshLog, TradingCalendar
from app.services import emotion_service as es
from app.services.common import upsert

D0, D1 = date(2026, 12, 2), date(2026, 12, 3)


def test_migration_creates_all_tables_and_seeds_categories(session):
    names = set(inspect(session.get_bind()).get_table_names())
    for t in ("market_daily", "market_snapshot", "stock_daily", "sector_daily", "fund_flow", "emotion_daily", "limit_up_daily", "portfolio", "portfolio_history", "watchlist",
              "refresh_logs", "etf_basic", "etf_daily", "etf_share_history", "etf_nav", "etf_premium", "etf_flow_estimate", "etf_category", "etf_watchlist", "etf_portfolio"):
        assert t in names, t
    assert [c.name for c in session.scalars(select(EtfCategory).order_by(EtfCategory.sort_order))] == ["宽基", "行业", "主题", "跨境", "债券", "商品"]


def test_fund_flow_caliber_is_required(session):
    from sqlalchemy.exc import IntegrityError

    try:
        session.execute(text("insert into fund_flow(trade_date,phase,entity_type,entity_code,window_days,source) values ('2026-12-03','close','industry','x',1,'t')"))
        session.commit()
        raise AssertionError("caliber 应为 NOT NULL")
    except IntegrityError:
        session.rollback()


def test_upsert_dedupes_and_updates(session):
    row = {"trade_date": D1, "phase": "close", "scope_code": "ALL_A", "source": "t", "amount": 1.0}
    upsert(session, MarketDaily, [row, {**row, "amount": 2.0}], "uq_market_daily_key", ["amount"])
    upsert(session, MarketDaily, [{**row, "amount": 3.0}], "uq_market_daily_key", ["amount"])
    session.commit()
    got = session.scalars(select(MarketDaily)).all()
    assert len(got) == 1 and float(got[0].amount) == 3.0


def _seed(s):
    for d in (D0, D1):
        s.add(TradingCalendar(trade_date=d, is_open=True))
    s.flush()


def _pool_ok(s, d, kind, n):
    for i in range(n):
        s.add(LimitUpDaily(trade_date=d, phase="close", pool_type=kind, code=f"60{i:04d}", consecutive_days=2 if (kind == "limit_up" and i < 10) else 1, source="t"))
    s.add(RefreshLog(module="limit_pools", ref=kind, trade_date=d, phase="close", status="ok"))


def _bars(s, d, amounts):
    cum = 0.0
    for i, a in enumerate(amounts):
        cum += a
        m = 575 + 5 * i
        s.add(MarketSnapshot(trade_date=d, minute_of_day=m, scope_code="TWO_MKT", amount_cum=cum, source="t"))


def test_emotion_marks_missing_not_zero_and_compares_same_time(session):
    _seed(session)
    _pool_ok(session, D0, "limit_up", 30)
    _pool_ok(session, D1, "limit_up", 40)
    _pool_ok(session, D1, "limit_down", 0)  # 抓取成功的空池 = 0，是有效数据
    _pool_ok(session, D1, "broken", 10)
    _bars(session, D0, [1e9] * 3)
    _bars(session, D1, [1.2e9] * 3)
    session.flush()
    row = es.compute_for_date(session, D1, "close")
    comps = {c["key"]: c for c in row.components["items"]}
    assert comps["advance_decline_ratio"]["available"] is False and comps["mainline_persistence"]["available"] is False
    assert comps["limit_up_down"]["available"] and comps["limit_up_down"]["raw"]["limit_down"] == 0
    assert comps["turnover_change"]["raw"]["prev_same_time_amount"] == 3e9 and comps["turnover_change"]["raw"]["ratio"] == 1.2
    assert float(row.coverage) < 1 and row.score is not None


def test_unfetched_pool_is_missing_not_zero(session):
    _seed(session)
    row = es.compute_for_date(session, D1, "close")
    assert row.score is None and float(row.coverage) == 0
    assert all(not c["available"] for c in row.components["items"])
    assert session.scalar(select(EmotionDaily)) is not None
