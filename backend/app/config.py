import os
from pathlib import Path

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+psycopg://astock:astock@localhost:5432/astock")
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
CONFIG_DIR = Path(__file__).parent / "config"
