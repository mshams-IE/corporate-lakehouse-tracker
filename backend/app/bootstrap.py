import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.models import WorkspaceMeta
from app.services.lifecycle import dedupe_checklists, ensure_lifecycle_stages
from app.services.lifecycle_defaults import DEFAULT_THRESHOLDS, default_blueprint

logger = logging.getLogger(__name__)
ALEMBIC_DIR = Path(__file__).resolve().parents[2] / "alembic"


def alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    return cfg


def _set_aside_unversioned_database() -> None:
    """A database created before migrations existed has tables but no version row; keep a copy and rebuild."""
    tables = set(inspect(engine).get_table_names())
    if "alembic_version" in tables or "use_cases" not in tables:
        return
    url = engine.url
    if url.get_backend_name() == "sqlite" and url.database:
        source = Path(url.database)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        copy = source.with_name(f"{source.stem}.pre-migration-{stamp}{source.suffix}")
        engine.dispose()
        shutil.copy2(source, copy)
        logger.warning("Existing database predates migrations. Copied to %s and rebuilding the schema.", copy)
    Base.metadata.drop_all(bind=engine)


def migrate() -> None:
    if not ALEMBIC_DIR.exists():
        logger.warning("alembic directory not found; creating tables directly")
        Base.metadata.create_all(bind=engine)
        return
    _set_aside_unversioned_database()
    engine.dispose()
    command.upgrade(alembic_config(), "head")


def init_db() -> None:
    get_settings().tracker_data_dir.mkdir(parents=True, exist_ok=True)
    migrate()
    db: Session = SessionLocal()
    try:
        ensure_lifecycle_stages(db)
        ws = db.query(WorkspaceMeta).first()
        if not ws:
            db.add(WorkspaceMeta(blueprint=default_blueprint(), settings={"thresholds": dict(DEFAULT_THRESHOLDS)}))
            db.commit()
        dedupe_checklists(db)
    finally:
        db.close()
