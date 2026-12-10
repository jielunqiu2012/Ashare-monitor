import os

from alembic import context
from sqlalchemy import create_engine

from app import models  # noqa: F401
from app.config import DATABASE_URL
from app.db import Base

config = context.config
url = config.get_main_option("sqlalchemy.url") or DATABASE_URL
target_metadata = Base.metadata


def run():
    engine = create_engine(url)
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run()
