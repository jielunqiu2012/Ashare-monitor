"""把各供应商 DataFrame 解析成统一结构。纯函数，不访问网络。
所有 parse_* 先校验必需字段：字段变化时抛 SchemaError，而不是悄悄填默认值。"""

from __future__ import annotations

import re
from datetime import date

import numpy as np
import pandas as pd

from app.domain import trading_rules as rules
from app.providers.base import SchemaError

THS_CALIBER = "同花顺(10jqka)供应商口径：按其自有算法对大/中/小单估算的净额，不是真实机构资金流入"
TENCENT_FLOW_CALIBER = "腾讯财经供应商口径的主力净流入，不是真实机构资金流入"

INDEX_CODES = {
    "sh000001": "上证指数",
    "sz399001": "深证成指",
    "sz399006": "创业板指",
    "sh000688": "科创50",
    "sh000300": "沪深300",
    "sz399106": "深证综指",
}


def require_columns(df: pd.DataFrame, cols: list[str], endpoint: str) -> None:
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise SchemaError(endpoint, missing, list(map(str, df.columns)))


def to_num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


def parse_pct_str(v) -> float:
    if v is None:
        return np.nan
    if isinstance(v, (int, float, np.number)):
        return float(v)
    s = str(v).strip().replace("%", "").replace(",", "")
    try:
        return float(s)
    except ValueError:
        return np.nan


def parse_money_str(v) -> float:
    """'5.99亿' / '-244.21万' / 1.5 -> 元；无法解析 -> NaN。"""
    if v is None:
        return np.nan
    if isinstance(v, (int, float, np.number)):
        return float(v)
    s = str(v).strip().replace(",", "")
    if s in ("", "--", "-", "nan", "None"):
        return np.nan
    mult = 1.0
    if s.endswith("亿"):
        mult, s = 1e8, s[:-1]
    elif s.endswith("万"):
        mult, s = 1e4, s[:-1]
    try:
        return float(s) * mult
    except ValueError:
        return np.nan


def strip_prefix(code: str) -> str:
    code = str(code).strip().lower()
    return code[2:] if code[:2] in ("sh", "sz", "bj") else code


def parse_spot_sina(raw: pd.DataFrame) -> pd.DataFrame:
    require_columns(raw, ["代码", "名称", "最新价", "涨跌幅", "昨收", "成交量", "成交额"], "stock_zh_a_spot_sina")
    df = pd.DataFrame({
        "code": raw["代码"].map(strip_prefix), "name": raw["名称"].astype(str), "price": to_num(raw["最新价"]),
        "pct_chg": to_num(raw["涨跌幅"]), "prev_close": to_num(raw["昨收"]), "volume": to_num(raw["成交量"]),
        "amount": to_num(raw["成交额"]), "open": to_num(raw["今开"]) if "今开" in raw.columns else np.nan,
        "time": raw["时间戳"].astype(str) if "时间戳" in raw.columns else None,
    })  # fmt: skip
    df = df[df["code"].map(rules.is_a_share_code)].copy()
    df["is_suspended"] = (df["volume"].fillna(0) == 0) & (df["open"].fillna(0) == 0)
    return df.reset_index(drop=True)


def parse_spot_tx(raw: pd.DataFrame) -> pd.DataFrame:
    require_columns(raw, ["code", "hsl", "lb", "zljlr"], "stock_zh_a_spot_tx")
    df = pd.DataFrame({
        "code": raw["code"].map(strip_prefix), "turnover_rate": to_num(raw["hsl"]), "volume_ratio": to_num(raw["lb"]),
        "main_net_inflow": to_num(raw["zljlr"]) * 1e4,
    })  # fmt: skip
    return df[df["code"].map(rules.is_a_share_code)].reset_index(drop=True)


def parse_index_minute_sina(raw: pd.DataFrame) -> pd.DataFrame:
    """新浪 5 分钟线，day 为 K 线结束时刻；返回每日累计成交额。"""
    require_columns(raw, ["day", "close", "amount"], "stock_zh_a_hist_min_sina")
    t = pd.to_datetime(raw["day"])
    df = pd.DataFrame({"trade_date": t.dt.date, "minute_of_day": t.dt.hour * 60 + t.dt.minute,
                       "close": to_num(raw["close"]), "amount": to_num(raw["amount"])})  # fmt: skip
    df = df[(df["minute_of_day"] > 570) & (df["minute_of_day"] <= 900)].sort_values(["trade_date", "minute_of_day"])
    df["amount_cum"] = df.groupby("trade_date")["amount"].cumsum()
    return df.reset_index(drop=True)


def parse_index_daily_tx(raw: pd.DataFrame) -> pd.DataFrame:
    require_columns(raw, ["date", "close", "amount"], "index_zh_daily_tx")
    df = pd.DataFrame({"trade_date": pd.to_datetime(raw["date"]).dt.date, "close": to_num(raw["close"]), "amount": to_num(raw["amount"])})
    df = df.sort_values("trade_date").reset_index(drop=True)
    df["pct_chg"] = (df["close"].pct_change() * 100)
    return df


def parse_legu(raw: pd.DataFrame) -> dict:
    require_columns(raw, ["item", "value"], "stock_market_activity_legu")
    return {str(r["item"]): r["value"] for _, r in raw.iterrows()}


def parse_pool(raw: pd.DataFrame, kind: str) -> pd.DataFrame:
    ep = {"limit_up": "stock_zt_pool_em", "limit_down": "stock_zt_pool_dtgc_em", "broken": "stock_zt_pool_zbgc_em"}[kind]
    if raw is None or raw.empty:
        return pd.DataFrame(columns=["code", "name", "pct_chg", "amount", "consecutive_days", "first_time", "last_time", "broken_count", "industry", "stat"])
    require_columns(raw, ["代码", "名称", "涨跌幅", "成交额"], ep)
    n = len(raw)
    consec = None
    if kind == "limit_up" and "连板数" in raw.columns:
        consec = to_num(raw["连板数"])
    elif kind == "limit_down" and "连续跌停" in raw.columns:
        consec = to_num(raw["连续跌停"])
    df = pd.DataFrame({
        "code": raw["代码"].astype(str).str.zfill(6), "name": raw["名称"].astype(str), "pct_chg": to_num(raw["涨跌幅"]),
        "amount": to_num(raw["成交额"]),
        "consecutive_days": consec if consec is not None else pd.Series([np.nan] * n),
        "first_time": raw["首次封板时间"].astype(str) if "首次封板时间" in raw.columns else None,
        "last_time": raw["最后封板时间"].astype(str) if "最后封板时间" in raw.columns else None,
        "broken_count": to_num(raw["炸板次数"]) if "炸板次数" in raw.columns else np.nan,
        "industry": raw["所属行业"].astype(str) if "所属行业" in raw.columns else None,
        "stat": raw["涨停统计"].astype(str) if "涨停统计" in raw.columns else None,
    })  # fmt: skip
    return df.reset_index(drop=True)


def parse_ths_industry_summary(raw: pd.DataFrame) -> pd.DataFrame:
    require_columns(raw, ["板块", "涨跌幅", "总成交额", "净流入", "上涨家数", "下跌家数"], "stock_board_industry_summary_ths")
    return pd.DataFrame({
        "name": raw["板块"].astype(str), "pct_chg": to_num(raw["涨跌幅"]), "amount": to_num(raw["总成交额"]) * 1e8,
        "net_inflow": to_num(raw["净流入"]) * 1e8, "up_count": to_num(raw["上涨家数"]), "down_count": to_num(raw["下跌家数"]),
        "leader": raw["领涨股"].astype(str) if "领涨股" in raw.columns else None,
        "leader_pct": to_num(raw["领涨股-涨跌幅"]) if "领涨股-涨跌幅" in raw.columns else np.nan,
    })  # fmt: skip


def parse_ths_group_flow(raw: pd.DataFrame, kind: str) -> pd.DataFrame:
    """同花顺行业/概念资金流，金额单位亿元。1 日榜涨跌幅列名为「行业-涨跌幅」，3/5 日为「阶段涨跌幅」。"""
    col = "行业"
    require_columns(raw, [col, "流入资金", "流出资金", "净额"], f"stock_fund_flow_{kind}_ths")
    pc = "行业-涨跌幅" if "行业-涨跌幅" in raw.columns else "阶段涨跌幅"
    require_columns(raw, [pc], f"stock_fund_flow_{kind}_ths")
    return pd.DataFrame({
        "name": raw[col].astype(str), "pct_chg": raw[pc].map(parse_pct_str), "inflow": to_num(raw["流入资金"]) * 1e8,
        "outflow": to_num(raw["流出资金"]) * 1e8, "net_inflow": to_num(raw["净额"]) * 1e8,
    })  # fmt: skip


def parse_ths_stock_flow(raw: pd.DataFrame) -> pd.DataFrame:
    require_columns(raw, ["股票代码", "股票简称", "净额"], "stock_fund_flow_individual_ths")
    pc = "涨跌幅" if "涨跌幅" in raw.columns else "阶段涨跌幅"
    return pd.DataFrame({
        "code": raw["股票代码"].astype(str).str.zfill(6), "name": raw["股票简称"].astype(str),
        "pct_chg": raw[pc].map(parse_pct_str) if pc in raw.columns else np.nan,
        "net_inflow": raw["净额"].map(parse_money_str),
        "inflow": raw["流入资金"].map(parse_money_str) if "流入资金" in raw.columns else np.nan,
        "outflow": raw["流出资金"].map(parse_money_str) if "流出资金" in raw.columns else np.nan,
    })  # fmt: skip


def parse_ths_history(raw: pd.DataFrame) -> pd.DataFrame:
    require_columns(raw, ["日期", "收盘价"], "stock_board_industry_index_ths")
    return pd.DataFrame({"trade_date": pd.to_datetime(raw["日期"]).dt.date, "close": to_num(raw["收盘价"]),
                         "amount": to_num(raw["成交额"]) if "成交额" in raw.columns else np.nan})  # fmt: skip


def parse_etf_spot_sina(raw: pd.DataFrame) -> pd.DataFrame:
    require_columns(raw, ["代码", "名称", "最新价", "涨跌幅", "昨收", "成交量", "成交额"], "fund_etf_category_sina")
    df = pd.DataFrame({
        "code": raw["代码"].map(strip_prefix), "name": raw["名称"].astype(str), "price": to_num(raw["最新价"]),
        "pct_chg": to_num(raw["涨跌幅"]), "prev_close": to_num(raw["昨收"]), "volume": to_num(raw["成交量"]), "amount": to_num(raw["成交额"]),
        "exchange": raw["代码"].astype(str).str[:2].str.upper(),
    })  # fmt: skip
    return df[df["code"].str.fullmatch(r"\d{6}")].reset_index(drop=True)


_NAV_COL = re.compile(r"^(\d{4}-\d{2}-\d{2})-单位净值$")


def parse_etf_nav_em(raw: pd.DataFrame) -> pd.DataFrame:
    """场内基金净值：日期编码在列名中（如 '2026-12-01-单位净值'），解析而不是写死。"""
    require_columns(raw, ["基金代码", "基金简称", "市价", "折价率"], "fund_exchange_nav_em")
    dates = sorted({m.group(1) for c in raw.columns if (m := _NAV_COL.match(str(c)))}, reverse=True)
    if not dates:
        raise SchemaError("fund_exchange_nav_em", ["{日期}-单位净值"], list(map(str, raw.columns)))
    frames = []
    for i, d in enumerate(dates):
        accum = to_num(raw[f"{d}-累计净值"]) if f"{d}-累计净值" in raw.columns else np.nan
        f = pd.DataFrame({"code": raw["基金代码"].astype(str).str.zfill(6), "name": raw["基金简称"].astype(str),
                          "nav_date": date.fromisoformat(d), "unit_nav": to_num(raw[f"{d}-单位净值"]), "accum_nav": accum})  # fmt: skip
        if i == 0:
            f["vendor_price"] = to_num(raw["市价"])
            f["vendor_discount_pct"] = raw["折价率"].map(parse_pct_str)
            f["fund_type"] = raw["类型"].astype(str) if "类型" in raw.columns else None
        frames.append(f)
    out = pd.concat(frames, ignore_index=True).dropna(subset=["unit_nav"])
    out.attrs["latest_nav_date"] = date.fromisoformat(dates[0])
    return out.reset_index(drop=True)


def parse_etf_shares_sse(raw: pd.DataFrame, expected: date) -> pd.DataFrame:
    """上交所 ETF 份额。必须校验返回的统计日期等于请求日期，防止拿到陈旧数据。"""
    require_columns(raw, ["基金代码", "基金简称", "统计日期", "基金份额"], "fund_etf_scale_sse")
    df = pd.DataFrame({
        "code": raw["基金代码"].astype(str).str.zfill(6), "name": raw["基金简称"].astype(str),
        "disclosure_date": pd.to_datetime(raw["统计日期"]).dt.date if len(raw) else raw["统计日期"], "shares": to_num(raw["基金份额"]), "exchange": "SH",
    })  # fmt: skip
    return df[df["disclosure_date"] == expected].dropna(subset=["shares"]).reset_index(drop=True)
