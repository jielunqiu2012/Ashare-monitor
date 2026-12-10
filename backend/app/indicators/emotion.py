"""情绪评分。独立纯函数模块。

权重 20/20/15/15/15/15；缺失分项绝不按 0 分计：按有效权重归一化并给出数据覆盖率。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.indicators.common import lin

DEFAULT_WEIGHTS = {
    "advance_decline_ratio": 20,
    "limit_up_down": 20,
    "streak_height_promotion": 15,
    "broken_board_rate": 15,
    "turnover_change": 15,
    "mainline_persistence": 15,
}
NAMES = {
    "advance_decline_ratio": "涨跌家数比",
    "limit_up_down": "涨停跌停",
    "streak_height_promotion": "连板高度及晋级率",
    "broken_board_rate": "炸板率",
    "turnover_change": "成交额变化（同刻对比）",
    "mainline_persistence": "主线持续性",
}
LEVELS = [
    (80, 100, "极度活跃"),
    (60, 79.999999, "偏强"),
    (40, 59.999999, "震荡分化"),
    (20, 39.999999, "偏弱"),
    (0, 19.999999, "恐慌退潮"),
]
MIN_COVERAGE = 0.6


def level_of(score: float) -> str:
    for lo, hi, label in LEVELS:
        if lo <= score <= hi:
            return label
    return "极度活跃" if score > 100 else "恐慌退潮"


@dataclass
class Component:
    key: str
    weight: float
    available: bool
    score: float | None
    raw: dict
    formula: str
    missing_reason: str | None = None

    def to_dict(self):
        return {"key": self.key, "name": NAMES[self.key], "weight": self.weight, "available": self.available,
                "score": None if self.score is None else round(self.score, 2), "raw": self.raw, "formula": self.formula,
                "missing_reason": self.missing_reason}


@dataclass
class EmotionResult:
    score: float | None
    level: str | None
    coverage: float
    low_coverage: bool
    components: list[dict] = field(default_factory=list)
    note: str = ""


def _comp(key, w, inputs, fn, formula, reason_if_none):
    data = inputs.get(key)
    if data is None:
        return Component(key, w, False, None, {}, formula, reason_if_none)
    try:
        sc, raw = fn(data, w)
    except ZeroDivisionError:
        return Component(key, w, False, None, dict(data), formula, "分母为 0，无法计算")
    if sc is None:
        return Component(key, w, False, None, raw, formula, raw.get("reason", "数据不足"))
    return Component(key, w, True, sc, raw, formula, None)


def compute(inputs: dict, weights: dict | None = None) -> EmotionResult:
    """inputs 每个键为 None 表示该分项数据缺失（而不是 0）。
    advance_decline_ratio: {up, down}
    limit_up_down: {limit_up, limit_down}
    streak_height_promotion: {max_streak, promotion_rate|None}
    broken_board_rate: {broken, limit_up}
    turnover_change: {ratio, label}
    mainline_persistence: {persist, top_n}
    """
    w = {**DEFAULT_WEIGHTS, **(weights or {})}

    def adv(d, wt):
        r = d["up"] / (d["up"] + d["down"])
        return wt * lin(r, 0.2, 0.8), {**d, "ratio": round(r, 4)}

    def lim(d, wt):
        up, dn = d["limit_up"], d["limit_down"]
        cnt = lin(up, 10, 80)
        ratio = up / (up + dn) if up + dn else 0.5
        return wt * (0.5 * cnt + 0.5 * lin(ratio, 0.3, 0.9)), {**d, "up_down_ratio": round(ratio, 4)}

    def streak(d, wt):
        h = lin(d["max_streak"], 1, 7)
        pr = d.get("promotion_rate")
        if pr is None:
            return wt * h, {**d, "note": "晋级率缺失（缺前一交易日涨停池），仅按连板高度计分"}
        return wt * (0.5 * h + 0.5 * lin(pr, 0.0, 0.5)), dict(d)

    def broken(d, wt):
        tot = d["broken"] + d["limit_up"]
        r = d["broken"] / tot
        return wt * (1 - lin(r, 0.0, 0.5)), {**d, "broken_rate": round(r, 4)}

    def turn(d, wt):
        return wt * lin(d["ratio"], 0.7, 1.3), dict(d)

    def main(d, wt):
        return wt * lin(d["persist"], 0, d["top_n"]), dict(d)

    fs = {
        "advance_decline_ratio": (adv, "上涨家数/(上涨+下跌)，0.2→0 分，0.8→满分，线性", "缺少全市场涨跌家数"),
        "limit_up_down": (lim, "50%×涨停家数(10→0,80→满) + 50%×涨停/(涨停+跌停)(0.3→0,0.9→满)", "缺少涨停/跌停池"),
        "streak_height_promotion": (streak, "50%×最高连板(1→0,7→满) + 50%×连板晋级率(0→0,0.5→满)", "缺少涨停池"),
        "broken_board_rate": (broken, "炸板/(炸板+涨停)，0.5→0 分，0→满分", "缺少炸板池或涨停池"),
        "turnover_change": (turn, "今日累计成交额 / 前一交易日同一时刻累计，0.7→0，1.3→满；盘中严禁与前日全天比较", "缺少可同刻对比的成交额数据"),
        "mainline_persistence": (main, "涨幅前 5 行业中近 3、5 日累计涨幅均为正的个数 / 5", "缺少行业历史"),
    }
    comps = [_comp(k, w[k], inputs, f, fm, why) for k, (f, fm, why) in fs.items()]
    total = sum(c.weight for c in comps)
    eff = sum(c.weight for c in comps if c.available)
    coverage = eff / total if total else 0.0
    if eff == 0:
        return EmotionResult(None, None, 0.0, True, [c.to_dict() for c in comps], "全部分项缺失，无法评分")
    score = sum(c.score for c in comps if c.available) / eff * 100
    miss = [NAMES[c.key] for c in comps if not c.available]
    note = f"数据覆盖率 {coverage * 100:.0f}%" + (f"，缺失：{'、'.join(miss)}，按有效权重归一化（不计 0 分）" if miss else "")
    return EmotionResult(round(score, 1), level_of(score), round(coverage, 4), coverage < MIN_COVERAGE, [c.to_dict() for c in comps], note)
