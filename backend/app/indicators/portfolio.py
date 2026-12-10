"""持仓估值与集中度。取不到现价的持仓不按成本价估值，标为未估值。"""

from __future__ import annotations


def value_positions(positions: list[dict], prices: dict[str, float | None]) -> dict:
    rows, mv_total, cost_valued, cost_all = [], 0.0, 0.0, 0.0
    unvalued = 0
    for p in positions:
        qty, cost = float(p["quantity"]), float(p["cost_price"])
        px = prices.get(p["code"])
        cost_all += qty * cost
        r = {**p, "quantity": qty, "cost_price": cost, "cost": qty * cost, "price": px}
        if px is None:
            r.update(valued=False, market_value=None, pnl=None, pnl_pct=None)
            unvalued += 1
        else:
            mv = qty * px
            r.update(valued=True, market_value=mv, pnl=mv - qty * cost, pnl_pct=(px / cost - 1) * 100 if cost else None)
            mv_total += mv
            cost_valued += qty * cost
        rows.append(r)
    for r in rows:
        r["weight_pct"] = (r["market_value"] / mv_total * 100) if r["valued"] and mv_total else None
    ind: dict[str, float] = {}
    for r in rows:
        if r["valued"]:
            ind[r.get("industry") or "未分类"] = ind.get(r.get("industry") or "未分类", 0) + r["market_value"]
    conc = sorted(({"industry": k, "market_value": v, "weight_pct": v / mv_total * 100} for k, v in ind.items()), key=lambda x: -x["market_value"]) if mv_total else []
    top1 = max((r["weight_pct"] for r in rows if r["weight_pct"] is not None), default=None)
    return {
        "positions": rows,
        "summary": {"total_market_value": mv_total, "total_cost_valued": cost_valued, "total_cost_all": cost_all,
                    "total_pnl": mv_total - cost_valued, "total_pnl_pct": ((mv_total / cost_valued - 1) * 100) if cost_valued else None,
                    "unvalued_count": unvalued, "count": len(rows), "top1_weight_pct": top1},
        "industry_concentration": conc,
    }
