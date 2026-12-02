import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.config import get_settings

KEEP_BACKUPS = 14


def sqlite_path() -> Path | None:
    url = get_settings().database_url
    if not url.startswith("sqlite:///"):
        return None
    return Path(url.removeprefix("sqlite:///"))


def make_backup(dest: Path) -> Path:
    """Consistent copy using SQLite's online backup API (safe while the app is writing)."""
    src_path = sqlite_path()
    if src_path is None or not src_path.exists():
        raise RuntimeError("Backups are only available for the SQLite database.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(src_path))
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return dest


def prune(directory: Path, keep: int = KEEP_BACKUPS) -> None:
    files = sorted(directory.glob("tracker-*.db"))
    for old in files[:-keep]:
        old.unlink(missing_ok=True)


def nightly_backup() -> Path | None:
    if sqlite_path() is None:
        return None
    directory = get_settings().tracker_data_dir / "backups"
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    dest = make_backup(directory / f"tracker-{stamp}.db")
    prune(directory)
    return dest
