"""Apply Alembic migrations and seed lifecycle defaults. Safe to run repeatedly."""

import sys
from pathlib import Path

_cml = next(
    (p for p in (Path.cwd() / "cml", Path.cwd()) if (p / "paths.py").is_file()),
    Path.cwd() / "cml",
)
if str(_cml) not in sys.path:
    sys.path.insert(0, str(_cml))
from paths import project_root

sys.path.insert(0, str(project_root() / "backend"))

from app.bootstrap import init_db  # noqa: E402

init_db()
print("Database is up to date.")