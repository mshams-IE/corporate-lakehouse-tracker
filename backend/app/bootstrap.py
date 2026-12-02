from sqlalchemy.orm import Session

from app.database import Base, SessionLocal, engine
from app.models import WorkspaceMeta
from app.services.lifecycle import dedupe_checklists, ensure_lifecycle_stages
from app.services.lifecycle_defaults import DEFAULT_THRESHOLDS, default_blueprint


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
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
