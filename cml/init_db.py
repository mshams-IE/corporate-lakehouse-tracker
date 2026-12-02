"""Apply Alembic migrations and seed lifecycle defaults. Safe to run repeatedly."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.bootstrap import init_db  # noqa: E402

init_db()
print("Database is up to date.")
