"""A股交易规则：板块识别、涨跌停幅度、ST/退市判断。"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal


def is_a_share_code(code: str) -> bool:
    code = str(code)
    if not re.fullmatch(r"\d{6}", code):
        return False
    return code.startswith(("600", "601", "603", "605", "688", "689", "000", "001", "002", "003", "300", "301", "302", "920")) or code.startswith(("43", "83", "87", "88"))


def board_of(code: str) -> str:
    if code.startswith("688") or code.startswith("689"):
        return "科创板"
    if code.startswith(("300", "301", "302")):
        return "创业板"
    if code.startswith(("920", "43", "83", "87", "88")) or code.startswith("8") or code.startswith("4"):
        return "北交所"
    if code.startswith(("600", "601", "603", "605")):
        return "沪主板"
    return "深主板"


def is_st(name: str | None) -> bool:
    return bool(name) and "ST" in name.upper().replace("＊", "*")


def is_delisting(name: str | None) -> bool:
    return bool(name) and ("退" in name)


def limit_pct(code: str, name: str | None = None) -> float:
    """涨跌幅限制（%）。ST 主板 5%，创业板/科创板 20%（ST 同 20%），北交所 30%，主板 10%。"""
    b = board_of(code)
    if b == "北交所":
        return 30.0
    if b in ("创业板", "科创板"):
        return 20.0
    return 5.0 if is_st(name) else 10.0


def limit_prices(prev_close: float, code: str, name: str | None = None) -> tuple[float, float]:
    p = Decimal(str(limit_pct(code, name))) / 100
    pc = Decimal(str(prev_close))
    up = (pc * (1 + p)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    dn = (pc * (1 - p)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return float(up), float(dn)


def limit_state(price: float, prev_close: float, code: str, name: str | None = None) -> str | None:
    """用价格而不是涨跌幅判断，避免四舍五入误判。"""
    up, dn = limit_prices(prev_close, code, name)
    if round(price, 2) >= up:
        return "limit_up"
    if round(price, 2) <= dn:
        return "limit_down"
    return None
