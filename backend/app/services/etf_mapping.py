from __future__ import annotations

from functools import lru_cache

import yaml

from app.config import CONFIG_DIR


@lru_cache(maxsize=1)
def _cfg() -> dict:
    return yaml.safe_load((CONFIG_DIR / "etf_mapping.yaml").read_text(encoding="utf-8"))


def classify_etf(name: str) -> dict:
    cfg = _cfg()
    cross = any(k in name for k in cfg.get("cross_border_keywords", []))
    for r in cfg["rules"]:
        if any(k in name for k in r["keywords"]):
            return {"category": r["category"], "direction": r.get("direction"), "industries": r.get("industry") or [],
                    "concepts": r.get("concept") or [], "is_cross_border": cross or r["category"] == "cross_border"}
    return {"category": None, "direction": None, "industries": [], "concepts": [], "is_cross_border": cross}
