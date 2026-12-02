import logging
from datetime import date, timedelta

from apscheduler.schedulers.background import BackgroundScheduler

from app.config import get_settings
from app.database import SessionLocal
from app.reports.pptx_export import build_deck
from app.services.backup import nightly_backup
from app.services.excel_io import export_xlsx
from app.services.metrics import record_snapshot
from app.services.reports_builder import collect_facts, digest_context, digest_html, local_structure

logger = logging.getLogger(__name__)
scheduler = BackgroundScheduler()


def outbox_dir():
    out = get_settings().tracker_data_dir / "reports" / "outbox" / "latest"
    out.mkdir(parents=True, exist_ok=True)
    return out


def write_outbox(db) -> list[str]:
    """Render the weekly HTML digest, workbook and SteerCo deck. Delivery is a separate job that never opens the database."""
    out = outbox_dir()
    end = date.today()
    start = end - timedelta(days=7)
    structure = local_structure(collect_facts(db, start, end, "weekly"), f"Weekly status: {start.isoformat()} to {end.isoformat()}")
    (out / "digest.html").write_text(digest_html(db), encoding="utf-8")
    (out / "portfolio.xlsx").write_bytes(export_xlsx(db))
    (out / "steerco.pptx").write_bytes(build_deck("Use case portfolio", f"{start.isoformat()} to {end.isoformat()}", structure, digest_context(db)))
    return ["digest.html", "portfolio.xlsx", "steerco.pptx"]


def weekly_digest():
    db = SessionLocal()
    try:
        write_outbox(db)
    except Exception:
        logger.exception("Weekly digest failed")
    finally:
        db.close()


def nightly():
    db = SessionLocal()
    try:
        record_snapshot(db)
    except Exception:
        logger.exception("Daily snapshot failed")
    finally:
        db.close()
    try:
        nightly_backup()
    except Exception:
        logger.exception("Nightly backup failed")


def start_scheduler():
    if scheduler.running:
        return
    scheduler.add_job(nightly, "cron", hour=2, minute=0, id="nightly", replace_existing=True)
    scheduler.add_job(weekly_digest, "cron", day_of_week="mon", hour=6, minute=0, id="digest", replace_existing=True)
    scheduler.start()
    logger.info("Scheduler started")


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
