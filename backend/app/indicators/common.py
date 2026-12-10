import math


def is_missing(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v))


def lin(x: float, lo: float, hi: float) -> float:
    """线性映射到 [0,1]。"""
    if hi == lo:
        return 0.0
    return max(0.0, min(1.0, (x - lo) / (hi - lo)))
