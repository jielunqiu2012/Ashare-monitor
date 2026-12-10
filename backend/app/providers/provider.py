"""数据源门面：每个方法 = 一次受控的供应商调用（节流/重试/超时/错误分类）+ 解析校验。"""

from __future__ import annotations

from datetime import date

import pandas as pd

from app.providers import parsers as P
from app.providers import runtime as R
from app.providers.base import SchemaError

_ak_mod = None


def _ak():
    global _ak_mod
    if _ak_mod is None:
        from app.providers import v8_guard

        v8_guard.install()
        import akshare

        _ak_mod = akshare
    return _ak_mod


def _d(d: date) -> str:
    return d.strftime("%Y%m%d")


def calendar() -> list[date]:
    df = R.fetch("sina", "calendar_trade_date_hist_sina", lambda: _ak().tool_trade_date_hist_sina() if hasattr(_ak(), "tool_trade_date_hist_sina") else _ak().calendar_trade_date_hist_sina(), ttl=3600)
    P.require_columns(df, ["trade_date"], "calendar_trade_date_hist_sina")
    return sorted(pd.to_datetime(df["trade_date"]).dt.date.tolist())


def spot_sina() -> pd.DataFrame:
    return P.parse_spot_sina(R.fetch("sina", "stock_zh_a_spot_sina", lambda: _ak().stock_zh_a_spot_sina(), timeout=120, retries=1))


def spot_tx() -> pd.DataFrame:
    return P.parse_spot_tx(R.fetch("tencent", "stock_zh_a_spot_tx", lambda: _ak().stock_zh_a_spot_tx(), timeout=120, retries=1))


def index_minute(symbol: str) -> pd.DataFrame:
    return P.parse_index_minute_sina(R.fetch("sina", f"index_minute:{symbol}", lambda: _ak().stock_zh_a_hist_min_sina(symbol=symbol, period="5"), timeout=40, retries=3))


def index_daily(symbol: str) -> pd.DataFrame:
    return P.parse_index_daily_tx(R.fetch("tencent", f"index_daily:{symbol}", lambda: _ak().index_zh_daily_tx(symbol=symbol), timeout=40))


def legu() -> dict:
    return P.parse_legu(R.fetch("legu", "stock_market_activity_legu", lambda: _ak().stock_market_activity_legu(), timeout=30))


_POOL_FN = {"limit_up": "stock_zt_pool_em", "limit_down": "stock_zt_pool_dtgc_em", "broken": "stock_zt_pool_zbgc_em"}


def pool(kind: str, d: date) -> pd.DataFrame:
    fn = _POOL_FN[kind]
    raw = R.fetch("eastmoney", f"{fn}", lambda: getattr(_ak(), fn)(date=_d(d)), timeout=40, retries=2)
    return P.parse_pool(raw, kind)


def industry_summary() -> pd.DataFrame:
    return P.parse_ths_industry_summary(R.fetch("ths", "stock_board_industry_summary_ths", lambda: _ak().stock_board_industry_summary_ths(), timeout=60))


_WIN = {1: "即时", 3: "3日排行", 5: "5日排行"}


def group_flow(kind: str, window: int) -> pd.DataFrame:
    fn = f"stock_fund_flow_{kind}_ths"
    return P.parse_ths_group_flow(R.fetch("ths", f"{fn}:{window}", lambda: getattr(_ak(), fn)(symbol=_WIN[window]), timeout=60), kind)


def stock_flow(window: int) -> pd.DataFrame:
    return P.parse_ths_stock_flow(R.fetch("ths", f"stock_fund_flow_individual_ths:{window}", lambda: _ak().stock_fund_flow_individual_ths(symbol=_WIN[window]), timeout=180, retries=1))


def industry_history(name: str, start: date, end: date) -> pd.DataFrame:
    raw = R.fetch("ths", "stock_board_industry_index_ths", lambda: _ak().stock_board_industry_index_ths(symbol=name, start_date=_d(start), end_date=_d(end)), timeout=40, retries=1)
    return P.parse_ths_history(raw)


def etf_spot() -> pd.DataFrame:
    return P.parse_etf_spot_sina(R.fetch("sina", "fund_etf_category_sina", lambda: _ak().fund_etf_category_sina(symbol="ETF基金"), timeout=60, retries=3))


def etf_nav() -> pd.DataFrame:
    return P.parse_etf_nav_em(R.fetch("eastmoney", "fund_exchange_nav_em", lambda: _ak().fund_exchange_nav_em(), timeout=60, retries=2))


def etf_shares_sse(d: date) -> pd.DataFrame:
    def call():
        try:
            return _ak().fund_etf_scale_sse(date=_d(d))
        except KeyError:  # 该日期尚未披露：AKShare 在空表上抛 KeyError
            return pd.DataFrame({"基金代码": [], "基金简称": [], "统计日期": [], "基金份额": []})

    return P.parse_etf_shares_sse(R.fetch("exchange", "fund_etf_scale_sse", call, timeout=40, retries=2), d)


def etf_shares_szse() -> pd.DataFrame:
    """深交所列表只提供「当前份额」，不带统计日期。"""
    raw = R.fetch("exchange", "fund_etf_scale_szse", lambda: _ak().fund_etf_scale_szse(), timeout=60, retries=4, backoff=3)
    P.require_columns(raw, ["基金代码", "基金简称", "基金份额"], "fund_etf_scale_szse")
    df = pd.DataFrame({"code": raw["基金代码"].astype(str).str.zfill(6), "name": raw["基金简称"].astype(str),
                       "shares": P.to_num(raw["基金份额"]), "exchange": "SZ"})  # fmt: skip
    return df.dropna(subset=["shares"]).reset_index(drop=True)


def etf_history(code: str, exchange: str) -> pd.DataFrame:
    sym = f"{exchange.lower()}{code}"
    raw = R.fetch("sina", f"fund_etf_hist_sina", lambda: _ak().fund_etf_hist_sina(symbol=sym), timeout=40, retries=2)
    P.require_columns(raw, ["date", "close", "amount"], "fund_etf_hist_sina")
    df = pd.DataFrame({"trade_date": pd.to_datetime(raw["date"]).dt.date, "close": P.to_num(raw["close"]), "amount": P.to_num(raw["amount"]), "volume": P.to_num(raw["volume"])})
    return df


__all__ = ["SchemaError"]
