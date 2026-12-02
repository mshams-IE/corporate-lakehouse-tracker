from sqlalchemy.orm import Session

from app.models import ActionItem, Dependency, UseCase
from app.services.audit import log_change


def apply_ops(db: Session, who: str, ops: list[dict]) -> list[dict]:
    changes: list[dict] = []
    for op in ops:
        kind = op.get("op")
        if kind == "update_use_case":
            uc = db.query(UseCase).filter(UseCase.id == op["id"]).first()
            if not uc:
                raise ValueError(f"Unknown use case {op['id']}")
            if op.get("expected_version") and uc.version != op["expected_version"]:
                raise ValueError("Version conflict on use case.")
            for field, value in op.get("fields", {}).items():
                if not hasattr(uc, field):
                    continue
                before = getattr(uc, field)
                if op.get("before") and op["before"].get(field) != before:
                    raise ValueError(f"Stale value for {field}")
                setattr(uc, field, value)
                changes.append({"path": f"use_cases/{uc.id}/{field}", "before": before, "after": value})
            uc.version += 1
        elif kind == "set_stage":
            uc = db.query(UseCase).filter(UseCase.id == op["id"]).first()
            if not uc:
                raise ValueError("Unknown use case")
            before = uc.stage
            uc.stage = op["stage"]
            uc.version += 1
            changes.append({"path": f"use_cases/{uc.id}/stage", "before": before, "after": op["stage"]})
        elif kind == "create_dependency":
            dep = Dependency(**op["fields"])
            db.add(dep)
            changes.append({"path": f"dependencies/{dep.id}", "before": None, "after": dep.name})
        elif kind == "create_action":
            item = ActionItem(**op["fields"])
            db.add(item)
            changes.append({"path": f"action_items/{item.id}", "before": None, "after": item.name})
        else:
            raise ValueError(f"Unknown op {kind}")
    log_change(db, who, "Change set applied", changes)
    db.commit()
    return changes