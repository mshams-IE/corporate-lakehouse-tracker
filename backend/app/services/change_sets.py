"""Typed change sets: the single write path for AI proposals, bulk edits and imports."""

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter, ValidationError
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.models import ActionItem, ChecklistItem, Dependency, EffortEntry, Role, UseCase
from app.services import records
from app.services.audit import log_change
from app.services.lifecycle import change_stage, set_state, touch


class OpUpdateUseCase(BaseModel):
    op: Literal["update_use_case"]
    id: str
    fields: dict[str, Any]
    before: dict[str, Any]
    expected_version: int | None = None


class OpCreateUseCase(BaseModel):
    op: Literal["create_use_case"]
    fields: dict[str, Any]
    stage: str = "Intake"


class OpSetStage(BaseModel):
    op: Literal["set_stage"]
    id: str
    stage: str
    reason: str = ""


class OpSetState(BaseModel):
    op: Literal["set_state"]
    id: str
    state: str
    reason: str = ""


class OpUpdateChecklist(BaseModel):
    op: Literal["update_checklist_item"]
    id: str
    fields: dict[str, Any]
    before: dict[str, Any]


class OpCreateAction(BaseModel):
    op: Literal["create_action"]
    use_case_id: str
    fields: dict[str, Any]
    checklist_item_id: str | None = None


class OpUpdateAction(BaseModel):
    op: Literal["update_action"]
    id: str
    fields: dict[str, Any]
    before: dict[str, Any]


class OpCreateDependency(BaseModel):
    op: Literal["create_dependency"]
    fields: dict[str, Any]


class OpUpdateDependency(BaseModel):
    op: Literal["update_dependency"]
    id: str
    fields: dict[str, Any]
    before: dict[str, Any]


class OpLogNote(BaseModel):
    op: Literal["log_note"]
    use_case_id: str
    text: str


class OpUpdateEffort(BaseModel):
    op: Literal["update_effort"]
    id: str
    fields: dict[str, Any]
    before: dict[str, Any]


ChangeOp = Annotated[
    Union[
        OpUpdateUseCase,
        OpCreateUseCase,
        OpSetStage,
        OpSetState,
        OpUpdateChecklist,
        OpCreateAction,
        OpUpdateAction,
        OpCreateDependency,
        OpUpdateDependency,
        OpUpdateEffort,
        OpLogNote,
    ],
    Field(discriminator="op"),
]
_adapter = TypeAdapter(list[ChangeOp])
MANAGER_OPS = {"set_stage", "set_state"}
MAX_OPS = 200


class ChangeSetError(ValueError):
    def __init__(self, message: str, index: int | None = None):
        super().__init__(message)
        self.index = index


def parse_ops(raw_ops: list[dict]) -> list[Any]:
    if len(raw_ops) > MAX_OPS:
        raise ChangeSetError(f"A change set can hold at most {MAX_OPS} operations")
    try:
        return _adapter.validate_python(raw_ops)
    except ValidationError as exc:
        first = exc.errors()[0]
        loc = first.get("loc", ())
        idx = loc[0] if loc and isinstance(loc[0], int) else None
        raise ChangeSetError(f"Invalid operation: {first.get('msg')} at {'.'.join(str(x) for x in loc)}", idx)


def _get(db: Session, model: type, ident: str, label: str):
    obj = db.get(model, ident)
    if not obj:
        raise ValueError(f"Unknown {label} {ident}")
    return obj


def _apply_one(db: Session, user: CurrentUser, op: Any) -> list[dict]:
    if op.op in MANAGER_OPS and user.role != Role.Manager.value:
        raise PermissionError("Only a Manager can change stage or state")
    if op.op == "update_use_case":
        uc = _get(db, UseCase, op.id, "use case")
        return records.update_record(db, "use_case", uc, op.fields, before=op.before, expected_version=op.expected_version)
    if op.op == "create_use_case":
        _uc, changes = records.create_use_case(db, op.fields, stage=op.stage)
        return changes
    if op.op == "set_stage":
        uc = _get(db, UseCase, op.id, "use case")
        before = uc.stage
        change_stage(db, uc, op.stage, user.username, op.reason)
        return [{"path": f"use_cases/{uc.id}/stage", "before": before, "after": op.stage}]
    if op.op == "set_state":
        uc = _get(db, UseCase, op.id, "use case")
        before = uc.state
        set_state(db, uc, op.state, user.username, op.reason)
        return [{"path": f"use_cases/{uc.id}/state", "before": before, "after": op.state}]
    if op.op == "update_checklist_item":
        item = _get(db, ChecklistItem, op.id, "checklist item")
        return records.update_record(db, "checklist", item, op.fields, before=op.before)
    if op.op == "create_action":
        _a, changes = records.create_action(db, op.use_case_id, op.fields, op.checklist_item_id)
        return changes
    if op.op == "update_action":
        action = _get(db, ActionItem, op.id, "action")
        return records.update_record(db, "action", action, op.fields, before=op.before)
    if op.op == "create_dependency":
        _d, changes = records.create_dependency(db, op.fields)
        return changes
    if op.op == "update_dependency":
        dep = _get(db, Dependency, op.id, "dependency")
        return records.update_record(db, "dependency", dep, op.fields, before=op.before)
    if op.op == "log_note":
        uc = _get(db, UseCase, op.use_case_id, "use case")
        text = op.text.strip()
        if not text:
            raise ValueError("A note needs text")
        touch(uc)
        return [{"path": f"use_cases/{uc.id}/note", "before": None, "after": text[:2000]}]
    if op.op == "update_effort":
        entry = _get(db, EffortEntry, op.id, "effort entry")
        return records.update_record(db, "effort", entry, op.fields, before=op.before)
    raise ValueError(f"Unknown op {op.op}")


def decorate(db: Session, changes: list[dict]) -> list[dict]:
    names: dict[str, str] = {}
    out = []
    for change in changes:
        parts = str(change.get("path", "")).split("/")
        label = change.get("label")
        if not label and len(parts) >= 2 and parts[0] == "use_cases":
            if parts[1] not in names:
                uc = db.get(UseCase, parts[1])
                names[parts[1]] = uc.name if uc else parts[1]
            label = names[parts[1]]
        out.append({**change, "label": label} if label else change)
    return out


def apply_ops(
    db: Session,
    user: CurrentUser,
    raw_ops: list[dict],
    description: str = "Change set applied",
    *,
    commit: bool = True,
) -> list[dict]:
    """Apply every op or none. Raises ChangeSetError/PermissionError and rolls back on failure."""
    ops = parse_ops(raw_ops)
    changes: list[dict] = []
    try:
        for index, op in enumerate(ops):
            try:
                changes.extend(_apply_one(db, user, op))
                db.flush()
            except PermissionError:
                raise
            except ValueError as exc:
                raise ChangeSetError(f"Operation {index + 1} ({op.op}): {exc}", index) from exc
        changes = decorate(db, changes)
        if changes:
            log_change(db, user.username, description or "Change set applied", changes)
        if commit:
            db.commit()
        return changes
    except Exception:
        db.rollback()
        raise


def preview_ops(db: Session, user: CurrentUser, raw_ops: list[dict]) -> dict:
    """Validate and describe a change set without saving anything."""
    try:
        ops = parse_ops(raw_ops)
    except ChangeSetError as exc:
        return {"ok": False, "errors": [{"index": exc.index, "message": str(exc)}], "changes": []}
    changes: list[dict] = []
    errors: list[dict] = []
    try:
        for index, op in enumerate(ops):
            try:
                changes.extend(_apply_one(db, user, op))
                db.flush()
            except (ValueError, PermissionError) as exc:
                errors.append({"index": index, "message": f"{op.op}: {exc}"})
        changes = decorate(db, changes)
    finally:
        db.rollback()
    return {"ok": not errors, "errors": errors, "changes": changes}
