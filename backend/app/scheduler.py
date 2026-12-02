import logging
from datetime import datetime, timezone
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler

from app.config import get_settings
from app.database import SessionLocal
from app.services.metrics import record_snapshot
from app.services.reports_builder import digest_html

logger = logging.getLogger(__name__)
scheduler = BackgroundScheduler()


def _backup_db():
    settings = get_settings()
    if settings.database_url.startswith("sqlite"):
        src = settings.tracker_data_dir / "tracker.db"
        if src.exists():
            dest = settings.tracker_data_dir / "backups"
            dest.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
            dest_file = dest / f"tracker-{stamp}.db"
            dest_file.write_bytes(src.read_bytes())


def _weekly_digest():
    db = SessionLocal()
    try:
        out = get_settings().tracker_data_dir / "reports" / "outbox" / "latest"
        out.mkdir(parents=True, exist_ok=True)
        html = digest_html(db)
        (out / "digest.html").write_text(html, encoding="utf-8")
        from app.services.excel_io import export_xlsx

        (out / "portfolio.xlsx").write_bytes(export_xlsx(db))
    finally:
        db.close()


def _daily_snapshot():
    db = SessionLocal()
    try:
        record_snapshot(db)
        _backup_db()
    finally:
        db.close()


def start_scheduler():
    if scheduler.running:
        return
    scheduler.add_job(_daily_snapshot, "cron", hour=2, minute=0, id="snapshot")
    scheduler.add_job(_weekly_digest, "cron", day_of_week="mon", hour=6, minute=0, id="digest")
    scheduler.start()
    logger.info("Scheduler started")