"""全部表。约定：

- 来自外部数据源的行带 source / as_of(数据时间，供应商未提供则为空) / fetched_at(抓取时间)。
- phase: 'intraday' 盘中 | 'close' 收盘，两者分开存储，唯一键含 phase。
- 约束均显式命名（uq_* / ix_*），便于 ON CONFLICT 与迁移。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base

J = JSON().with_variant(JSONB(), "postgresql")
N = Numeric(24, 6)


class Prov:
    source: Mapped[str] = mapped_column(String(64))
    as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TradingCalendar(Base):
    __tablename__ = "trading_calendar"
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True)
    is_open: Mapped[bool] = mapped_column(Boolean, default=True)


class MarketDaily(Prov, Base):
    """scope_code: ALL_A 全A、指数代码(sh000001...)、TWO_MKT 沪深两市成交额。"""

    __tablename__ = "market_daily"
    __table_args__ = (UniqueConstraint("trade_date", "phase", "scope_code", name="uq_market_daily_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    phase: Mapped[str] = mapped_column(String(10))
    scope_code: Mapped[str] = mapped_column(String(16))
    name: Mapped[str | None] = mapped_column(String(32), nullable=True)
    close: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    pct_chg: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    amount: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    up_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    down_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    flat_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    suspended_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class MarketSnapshot(Prov, Base):
    """分钟级累计成交额（来自指数 5 分钟线，minute_of_day 为 K 线结束时刻）。"""

    __tablename__ = "market_snapshot"
    __table_args__ = (UniqueConstraint("trade_date", "minute_of_day", "scope_code", name="uq_market_snapshot_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    minute_of_day: Mapped[int] = mapped_column(Integer)
    scope_code: Mapped[str] = mapped_column(String(16))
    amount_cum: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    price: Mapped[Decimal | None] = mapped_column(N, nullable=True)


class StockBasic(Base):
    __tablename__ = "stock_basic"
    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32), nullable=True)
    board: Mapped[str | None] = mapped_column(String(8), nullable=True)
    is_st: Mapped[bool] = mapped_column(Boolean, default=False)
    is_delisting: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StockDaily(Prov, Base):
    __tablename__ = "stock_daily"
    __table_args__ = (UniqueConstraint("trade_date", "phase", "code", name="uq_stock_daily_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    phase: Mapped[str] = mapped_column(String(10))
    code: Mapped[str] = mapped_column(String(8), index=True)
    price: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    prev_close: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    pct_chg: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    amount: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    volume: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    turnover_rate: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    volume_ratio: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    main_net_inflow: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    is_suspended: Mapped[bool] = mapped_column(Boolean, default=False)


class SectorDaily(Prov, Base):
    __tablename__ = "sector_daily"
    __table_args__ = (UniqueConstraint("trade_date", "phase", "sector_type", "name", name="uq_sector_daily_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    phase: Mapped[str] = mapped_column(String(10))
    sector_type: Mapped[str] = mapped_column(String(10))  # industry / concept
    name: Mapped[str] = mapped_column(String(64))
    pct_chg: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    amount: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    up_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    down_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    index_close: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    net_inflow: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    leader: Mapped[str | None] = mapped_column(String(32), nullable=True)
    leader_pct: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    score: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    score_detail: Mapped[dict | None] = mapped_column(J, nullable=True)


class FundFlow(Prov, Base):
    __tablename__ = "fund_flow"
    __table_args__ = (UniqueConstraint("trade_date", "phase", "entity_type", "entity_code", "window_days", name="uq_fund_flow_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    phase: Mapped[str] = mapped_column(String(10))
    entity_type: Mapped[str] = mapped_column(String(10))  # market / industry / concept / stock
    entity_code: Mapped[str] = mapped_column(String(64))
    entity_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    window_days: Mapped[int] = mapped_column(Integer)
    net_inflow: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    inflow: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    outflow: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    pct_chg: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    caliber: Mapped[str] = mapped_column(Text)


class EmotionDaily(Base):
    __tablename__ = "emotion_daily"
    __table_args__ = (UniqueConstraint("trade_date", "phase", name="uq_emotion_daily_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    phase: Mapped[str] = mapped_column(String(10))
    score: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    level: Mapped[str | None] = mapped_column(String(16), nullable=True)
    coverage: Mapped[Decimal] = mapped_column(N)
    components: Mapped[dict] = mapped_column(J)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LimitUpDaily(Prov, Base):
    __tablename__ = "limit_up_daily"
    __table_args__ = (UniqueConstraint("trade_date", "phase", "pool_type", "code", name="uq_limit_up_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    phase: Mapped[str] = mapped_column(String(10))
    pool_type: Mapped[str] = mapped_column(String(12))  # limit_up / limit_down / broken
    code: Mapped[str] = mapped_column(String(8))
    name: Mapped[str | None] = mapped_column(String(32), nullable=True)
    pct_chg: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    amount: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    consecutive_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    first_time: Mapped[str | None] = mapped_column(String(8), nullable=True)
    last_time: Mapped[str | None] = mapped_column(String(8), nullable=True)
    broken_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    industry: Mapped[str | None] = mapped_column(String(32), nullable=True)
    stat: Mapped[str | None] = mapped_column(String(16), nullable=True)


class Portfolio(Base):
    __tablename__ = "portfolio"
    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(32), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(N)
    cost_price: Mapped[Decimal] = mapped_column(N)
    industry: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_margin: Mapped[bool] = mapped_column(Boolean, default=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PortfolioAccount(Base):
    __tablename__ = "portfolio_account"
    id: Mapped[int] = mapped_column(primary_key=True)
    cash: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    margin_debt: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    collateral_asset: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    net_asset: Mapped[Decimal | None] = mapped_column(N, nullable=True)


class PortfolioHistory(Base):
    __tablename__ = "portfolio_history"
    __table_args__ = (UniqueConstraint("snapshot_date", name="uq_portfolio_history_date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    snapshot_date: Mapped[date] = mapped_column(Date)
    summary: Mapped[dict] = mapped_column(J)
    positions: Mapped[list] = mapped_column(J)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Watchlist(Base):
    __tablename__ = "watchlist"
    __table_args__ = (UniqueConstraint("code", name="uq_watchlist_code"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(8))
    name: Mapped[str | None] = mapped_column(String(32), nullable=True)
    group_name: Mapped[str] = mapped_column(String(32), default="默认")
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


class RefreshLog(Base):
    __tablename__ = "refresh_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    module: Mapped[str] = mapped_column(String(32), index=True)
    ref: Mapped[str | None] = mapped_column(String(64), nullable=True)  # 如 limit_up 池类型
    trade_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    phase: Mapped[str | None] = mapped_column(String(10), nullable=True)
    status: Mapped[str] = mapped_column(String(10))  # ok / partial / error
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    rows: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


class ProviderStatus(Base):
    __tablename__ = "provider_status"
    endpoint: Mapped[str] = mapped_column(String(64), primary_key=True)
    group: Mapped[str] = mapped_column(String(16))
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_fail_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_rows: Mapped[int | None] = mapped_column(Integer, nullable=True)


class RefreshJob(Base):
    __tablename__ = "refresh_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    module: Mapped[str] = mapped_column(String(32))
    params: Mapped[dict | None] = mapped_column(J, nullable=True)
    status: Mapped[str] = mapped_column(String(10), index=True)  # pending/running/done/failed
    progress: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[dict | None] = mapped_column(J, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Heartbeat(Base):
    __tablename__ = "heartbeat"
    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    beat_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AppConfig(Base):
    __tablename__ = "app_config"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(J)


# ---------------- ETF ----------------
class EtfCategory(Base):
    __tablename__ = "etf_category"
    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(16))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class EtfBasic(Base):
    __tablename__ = "etf_basic"
    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    exchange: Mapped[str] = mapped_column(String(2))
    category: Mapped[str | None] = mapped_column(String(16), nullable=True)
    direction: Mapped[str | None] = mapped_column(String(32), nullable=True)
    industries: Mapped[list | None] = mapped_column(J, nullable=True)
    concepts: Mapped[list | None] = mapped_column(J, nullable=True)
    is_cross_border: Mapped[bool] = mapped_column(Boolean, default=False)
    fund_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EtfDaily(Prov, Base):
    __tablename__ = "etf_daily"
    __table_args__ = (UniqueConstraint("trade_date", "phase", "code", name="uq_etf_daily_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    phase: Mapped[str] = mapped_column(String(10))
    code: Mapped[str] = mapped_column(String(8), index=True)
    price: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    prev_close: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    pct_chg: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    amount: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    volume: Mapped[Decimal | None] = mapped_column(N, nullable=True)


class EtfShareHistory(Prov, Base):
    """交易所披露的份额（T+1）。disclosure_date 为实际披露的统计日期。"""

    __tablename__ = "etf_share_history"
    __table_args__ = (UniqueConstraint("code", "disclosure_date", name="uq_etf_share_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(8), index=True)
    disclosure_date: Mapped[date] = mapped_column(Date, index=True)
    shares: Mapped[Decimal] = mapped_column(N)
    est_scale: Mapped[Decimal | None] = mapped_column(N, nullable=True)  # 份额 × 当日已知净值，估算


class EtfNav(Prov, Base):
    __tablename__ = "etf_nav"
    __table_args__ = (UniqueConstraint("code", "nav_date", name="uq_etf_nav_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(8), index=True)
    nav_date: Mapped[date] = mapped_column(Date)
    unit_nav: Mapped[Decimal] = mapped_column(N)
    accum_nav: Mapped[Decimal | None] = mapped_column(N, nullable=True)


class EtfPremium(Prov, Base):
    """溢价率口径：正数 = 溢价（市价高于净值）。"""

    __tablename__ = "etf_premium"
    __table_args__ = (UniqueConstraint("trade_date", "phase", "code", name="uq_etf_premium_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    phase: Mapped[str] = mapped_column(String(10))
    code: Mapped[str] = mapped_column(String(8), index=True)
    price: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    nav: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    nav_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    premium_pct: Mapped[Decimal | None] = mapped_column(N, nullable=True)


class EtfFlowEstimate(Base):
    """成交额变化 / 份额变化 / 净值变化 三者分列，估算申赎仅为 份额变化×净值。"""

    __tablename__ = "etf_flow_estimate"
    __table_args__ = (UniqueConstraint("trade_date", "code", "window_days", name="uq_etf_flow_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, index=True)
    code: Mapped[str] = mapped_column(String(8), index=True)
    window_days: Mapped[int] = mapped_column(Integer)
    amount_change_pct: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    share_change_pct: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    nav_change_pct: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    est_net_creation: Mapped[Decimal | None] = mapped_column(N, nullable=True)
    share_from_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    share_to_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    method: Mapped[str] = mapped_column(String(16), default="share_x_nav")
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EtfWatchlist(Base):
    __tablename__ = "etf_watchlist"
    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class EtfPortfolio(Base):
    __tablename__ = "etf_portfolio"
    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    quantity: Mapped[Decimal] = mapped_column(N)
    cost_price: Mapped[Decimal] = mapped_column(N)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)


__all__ = [n for n in dir() if n[0].isupper() and n not in ("J", "N")]
BigInt = BigInteger
