from datetime import date

from app.models import TradingCalendar


def seed_calendar(client):
    from app.db import SessionLocal
    from app.domain.market_clock import now_cn

    with SessionLocal() as s:
        today = now_cn().date()
        for i in range(10):
            s.add(TradingCalendar(trade_date=date.fromordinal(today.toordinal() - i), is_open=True))
        s.commit()


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["db"] == "ok"


def test_overview_without_data_reports_unavailable_with_reason(client):
    seed_calendar(client)
    j = client.get("/api/overview").json()
    assert j["available"] is False and "刷新" in j["reason"]


def test_overview_rejects_non_trading_date(client):
    seed_calendar(client)
    assert client.get("/api/overview?date=2000-01-01").status_code == 400
    assert client.get("/api/overview?date=abc").status_code == 400


def test_portfolio_crud_and_unvalued(client):
    seed_calendar(client)
    assert client.post("/api/portfolio", json={"code": "abc", "quantity": 1, "cost_price": 1}).status_code == 400
    assert client.post("/api/portfolio", json={"code": "600519", "name": "贵州茅台", "quantity": 100, "cost_price": 1500}).status_code == 200
    body = client.get("/api/portfolio").json()
    pos = body["result"]["positions"][0]
    assert pos["valued"] is False and pos["market_value"] is None and body["result"]["summary"]["unvalued_count"] == 1
    assert client.delete("/api/portfolio/600519").status_code == 200
    assert client.get("/api/portfolio").json()["result"]["positions"] == []


def test_watchlist_add_duplicate_and_delete(client):
    seed_calendar(client)
    assert client.post("/api/watchlist", json={"code": "600519"}).status_code == 200
    assert client.post("/api/watchlist", json={"code": "600519"}).status_code == 409
    rows = client.get("/api/watchlist").json()["rows"]
    assert rows[0]["stale"] is True  # 无当日行情不拿旧价冒充
    assert client.delete(f"/api/watchlist/{rows[0]['id']}").status_code == 200


def test_refresh_enqueue_reuses_pending_job(client):
    a = client.post("/api/refresh", json={"module": "global"}).json()
    b = client.post("/api/refresh", json={"module": "global"}).json()
    assert a["id"] == b["id"] and a["status"] == "pending"
    assert client.post("/api/refresh", json={"module": "nope"}).status_code == 400
