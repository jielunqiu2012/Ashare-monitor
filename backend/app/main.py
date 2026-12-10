import logging

from fastapi import FastAPI

from app.api import etf_api, flow, health, overview, refresh, user_api
from app.config import LOG_LEVEL

logging.basicConfig(level=LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s %(message)s")
app = FastAPI(title="A股市场监控与复盘系统", version="1.0")
for r in (health.router, overview.router, flow.router, etf_api.router, user_api.router, refresh.router):
    app.include_router(r, prefix="/api")
