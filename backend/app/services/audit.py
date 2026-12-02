from sqlalchemy.orm import Session

from app.models import AuditLog, new_id


def log_change(db: Session, who: str, what: str, changes: list[dict]) -> None:
    db.add(AuditLog(id=new_id(), who=who, what=what, changes=changes))