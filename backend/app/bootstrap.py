import json
from pathlib import Path

from sqlalchemy.orm import Session

from app.database import Base, SessionLocal, engine
from app.legacy_import import import_workspace
from app.models import WorkspaceMeta
from app.services.lifecycle import ensure_lifecycle_stages
from app.services.lifecycle_defaults import default_blueprint


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        ensure_lifecycle_stages(db)
        if not db.query(WorkspaceMeta).first():
            db.add(WorkspaceMeta(blueprint=default_blueprint()))
            db.commit()
    finally:
        db.close()


def load_demo_if_empty(db: Session) -> bool:
    import os
    from app.models import UseCase

    if os.environ.get("TRACKER_SKIP_DEMO"):
        return False
    if db.query(UseCase).count():
        return False
    seed_path = Path(__file__).resolve().parents[2] / "tests/fixtures/legacy_seed.json"
    if not seed_path.exists():
        seed_path = Path("/tmp/legacy-seed.json")
    if seed_path.exists():
        payload = json.loads(seed_path.read_text())
        import_workspace(db, payload)
        return True
    return False