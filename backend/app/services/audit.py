from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from app.models import AuditLog, new_id


def _case_ids(changes: list[dict]) -> list[str]:
    ids: list[str] = []
    for change in changes:
        path = str(change.get("path", ""))
        parts = path.split("/")
        if len(parts) >= 2 and parts[0] in ("use_cases", "cases") and parts[1] not in ids:
            ids.append(parts[1])
    return ids


def log_change(
    db: Session,
    who: str,
    what: str,
    changes: list[dict[str, Any]],
    *,
    use_case_ids: list[str] | None = None,
    reason: str = "",
) -> AuditLog:
    safe = jsonable_encoder(changes)
    ids = list(dict.fromkeys([*(use_case_ids or []), *_case_ids(safe)]))
    row = AuditLog(id=new_id(), who=who, what=what[:400], reason=reason or "", use_case_ids=ids, changes=safe)
    db.add(row)
    return row
