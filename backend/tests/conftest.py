import os
import uuid

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://astock:astock@localhost:5432/astock")


@pytest.fixture
def db_url():
    """每个测试一个临时数据库（迁移到 head），结束即删除；绝不触碰业务库。"""
    base = make_url(os.environ["DATABASE_URL"])
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    name = f"astock_test_{uuid.uuid4().hex[:10]}"
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = base.set(database=name).render_as_string(hide_password=False)
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    yield url
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


@pytest.fixture
def session(db_url):
    eng = create_engine(db_url)
    s = sessionmaker(bind=eng, expire_on_commit=False)()
    yield s
    s.close()
    eng.dispose()


@pytest.fixture
def client(db_url):
    from fastapi.testclient import TestClient

    from app.db import SessionLocal
    from app.main import app

    eng = create_engine(db_url)
    old = SessionLocal.kw.get("bind")
    SessionLocal.configure(bind=eng)
    yield TestClient(app)
    SessionLocal.configure(bind=old)
    eng.dispose()
