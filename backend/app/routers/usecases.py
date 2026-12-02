from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import CurrentUser, contributor, manager
from app.database import get_db
from app.models import ActionItem, ChecklistItem, CustomFieldDef, Dependency, EffortEntry, PortfolioView, Report, Resource, UseCase, new_id
from app.services import records
from app.services.alerts import health_suggestions
from app.services.audit import log_change
from app.services.change_sets import ChangeSetError, apply_ops
from app.services.lifecycle import GateError, advance_stage, change_stage, set_state, stage_names, touch
from app.services.records import ConflictError
from app.services.views import (
    action_dict,
    checklist_dict,
    custom_field_defs,
    dependency_dict,
    effort_dict,
    portfolio_rows,
    use_case_detail,
    use_case_dict,
)

router = APIRouter()


def _case(db: Session, case_id: str) -> UseCase:
    uc = db.get(UseCase, case_id)
    if not uc:
        raise HTTPException(404, "Use case not found")
    return uc


def _bad(exc: Exception):
    if isinstance(exc, GateError):
        raise HTTPException(409, {"message": str(exc), "gate_errors": exc.errors})
    if isinstance(exc, ConflictError):
        raise HTTPException(409, str(exc))
    raise HTTPException(400, str(exc))


# ---------------------------------------------------------------- portfolio


@router.get("/portfolio")
def portfolio(db: Session = Depends(get_db)):
    return {
        "rows": portfolio_rows(db),
        "custom_fields": custom_field_defs(db),
        "stages": stage_names(db),
        "people": [{"id": r.id, "name": r.name} for r in db.query(Resource).order_by(Resource.name)],
    }


class CreateUseCase(BaseModel):
    fields: dict[str, Any]
    stage: str = "Intake"


@router.post("/use-cases")
def create_use_case(body: CreateUseCase, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    try:
        uc, changes = records.create_use_case(db, body.fields, stage=body.stage)
        log_change(db, user.username, f"Created use case {uc.name}", changes, use_case_ids=[uc.id])
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return {"id": uc.id}


class BulkEdit(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=200)
    fields: dict[str, Any]


@router.post("/use-cases/bulk")
def bulk_edit(body: BulkEdit, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    ops = []
    for case_id in body.ids:
        uc = _case(db, case_id)
        before = {}
        for name in body.fields:
            before[name] = (uc.custom_fields or {}).get(name[3:]) if name.startswith("cf.") else getattr(uc, name, None)
        ops.append({"op": "update_use_case", "id": case_id, "fields": body.fields, "before": _jsonable(before)})
    try:
        changes = apply_ops(db, user, ops, f"Bulk edit of {len(body.ids)} use case(s)")
    except (ChangeSetError, ValueError) as exc:
        _bad(exc)
    return {"changed": len(changes)}


def _jsonable(value: Any) -> Any:
    from fastapi.encoders import jsonable_encoder

    return jsonable_encoder(value)


@router.get("/use-cases/{case_id}")
def detail(case_id: str, db: Session = Depends(get_db)):
    return use_case_detail(db, _case(db, case_id))


class PatchUseCase(BaseModel):
    version: int
    fields: dict[str, Any]


@router.patch("/use-cases/{case_id}")
def patch_use_case(case_id: str, body: PatchUseCase, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    uc = _case(db, case_id)
    try:
        changes = records.update_record(db, "use_case", uc, body.fields, expected_version=body.version)
        if changes:
            log_change(db, user.username, f"Updated {uc.name}", changes, use_case_ids=[uc.id])
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return {"version": uc.version, "changed": len(changes)}


def _unlink_case(db: Session, case_id: str) -> None:
    for dep in db.query(Dependency).all():
        if case_id in (dep.use_case_ids or []):
            dep.use_case_ids = [i for i in dep.use_case_ids if i != case_id]
    for e in db.query(EffortEntry).filter(EffortEntry.use_case_id == case_id):
        e.use_case_id = None
    for r in db.query(Report).filter(Report.use_case_id == case_id):
        r.use_case_id = None


@router.delete("/use-cases/{case_id}")
def delete_use_case(case_id: str, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    uc = _case(db, case_id)
    name = uc.name
    _unlink_case(db, case_id)
    db.delete(uc)
    log_change(db, user.username, f"Deleted use case {name}", [{"path": f"use_cases/{case_id}", "before": name, "after": None}], use_case_ids=[case_id])
    db.commit()
    return {"ok": True}


class BulkDelete(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=200)


@router.post("/use-cases/bulk-delete")
def bulk_delete(body: BulkDelete, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    cases = [_case(db, case_id) for case_id in dict.fromkeys(body.ids)]
    for uc in cases:
        _unlink_case(db, uc.id)
        db.delete(uc)
    names = ", ".join(uc.name for uc in cases)
    changes = [{"path": f"use_cases/{uc.id}", "before": uc.name, "after": None} for uc in cases]
    log_change(db, user.username, f"Deleted {len(cases)} use case(s): {names}"[:500], changes, use_case_ids=[uc.id for uc in cases])
    db.commit()
    return {"deleted": len(cases)}


class StageIn(BaseModel):
    stage: str
    reason: str = ""


@router.post("/use-cases/{case_id}/stage")
def move_stage(case_id: str, body: StageIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    uc = _case(db, case_id)
    try:
        change_stage(db, uc, body.stage, user.username, body.reason)
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return {"stage": uc.stage, "version": uc.version}


class AdvanceIn(BaseModel):
    override_reason: str | None = None


@router.post("/use-cases/{case_id}/advance")
def advance(case_id: str, body: AdvanceIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    uc = _case(db, case_id)
    try:
        nxt = advance_stage(db, uc, user.username, body.override_reason)
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return {"stage": nxt, "version": uc.version}


class StateIn(BaseModel):
    state: str
    reason: str = ""


@router.post("/use-cases/{case_id}/state")
def change_state(case_id: str, body: StateIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    uc = _case(db, case_id)
    try:
        set_state(db, uc, body.state, user.username, body.reason)
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return {"state": uc.state, "version": uc.version}


@router.post("/use-cases/{case_id}/health/accept")
def accept_health(case_id: str, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    uc = _case(db, case_id)
    suggestion = health_suggestions(db)[case_id]["health"]
    changes = records.update_record(db, "use_case", uc, {"health": suggestion})
    if changes:
        log_change(db, user.username, f"Accepted suggested health for {uc.name}", changes, use_case_ids=[uc.id])
    db.commit()
    return {"health": uc.health, "version": uc.version}


# ---------------------------------------------------------------- checklist


class ChecklistCreate(BaseModel):
    stage: str
    title: str
    hint: str = ""


@router.post("/use-cases/{case_id}/checklist")
def add_checklist_item(case_id: str, body: ChecklistCreate, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    uc = _case(db, case_id)
    try:
        item = records.create_checklist_item(db, uc, body.stage, body.title, body.hint)
        log_change(db, user.username, f"Added checklist item to {uc.name}", [{"path": f"use_cases/{uc.id}/checklist/{item.id}", "before": None, "after": item.title}])
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return checklist_dict(item)


class FieldsIn(BaseModel):
    fields: dict[str, Any]
    version: int | None = None


@router.patch("/checklist/{item_id}")
def patch_checklist(item_id: str, body: FieldsIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    item = db.get(ChecklistItem, item_id)
    if not item:
        raise HTTPException(404, "Checklist item not found")
    try:
        changes = records.update_record(db, "checklist", item, body.fields)
        if changes:
            log_change(db, user.username, f"Updated checklist: {item.title}", changes)
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return checklist_dict(item)


@router.delete("/checklist/{item_id}")
def delete_checklist(item_id: str, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    item = db.get(ChecklistItem, item_id)
    if not item:
        raise HTTPException(404, "Checklist item not found")
    changes = records.delete_record(db, "checklist", item)
    log_change(db, user.username, f"Removed checklist item {item.title}", [{**changes[0], "path": f"use_cases/{item.use_case_id}/checklist/{item.id}"}])
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- actions


class ActionCreate(BaseModel):
    fields: dict[str, Any]
    checklist_item_id: str | None = None


@router.post("/use-cases/{case_id}/actions")
def add_action(case_id: str, body: ActionCreate, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    try:
        action, changes = records.create_action(db, case_id, body.fields, body.checklist_item_id)
        log_change(db, user.username, "Added action item", changes)
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return action_dict(action)


@router.patch("/actions/{action_id}")
def patch_action(action_id: str, body: FieldsIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    action = db.get(ActionItem, action_id)
    if not action:
        raise HTTPException(404, "Action not found")
    try:
        changes = records.update_record(db, "action", action, body.fields, expected_version=body.version)
        if changes:
            log_change(db, user.username, f"Updated action: {action.name}", changes)
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return action_dict(action)


@router.delete("/actions/{action_id}")
def delete_action(action_id: str, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    action = db.get(ActionItem, action_id)
    if not action:
        raise HTTPException(404, "Action not found")
    uc = db.get(UseCase, action.use_case_id)
    log_change(db, user.username, f"Removed action {action.name}", [{"path": f"use_cases/{action.use_case_id}/actions/{action.id}", "before": action.name, "after": None}])
    db.delete(action)
    if uc:
        touch(uc)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- dependencies


@router.get("/dependencies")
def list_dependencies(db: Session = Depends(get_db)):
    return [dependency_dict(d) for d in db.query(Dependency).order_by(Dependency.opened_at)]


class RecordCreate(BaseModel):
    fields: dict[str, Any]


@router.post("/dependencies")
def add_dependency(body: RecordCreate, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    try:
        dep, changes = records.create_dependency(db, body.fields)
        log_change(db, user.username, f"Added dependency {dep.name}", changes, use_case_ids=dep.use_case_ids or [])
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return dependency_dict(dep)


@router.patch("/dependencies/{dep_id}")
def patch_dependency(dep_id: str, body: FieldsIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    dep = db.get(Dependency, dep_id)
    if not dep:
        raise HTTPException(404, "Dependency not found")
    try:
        changes = records.update_record(db, "dependency", dep, body.fields, expected_version=body.version)
        if changes:
            log_change(db, user.username, f"Updated dependency {dep.name}", changes, use_case_ids=dep.use_case_ids or [])
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return dependency_dict(dep)


@router.delete("/dependencies/{dep_id}")
def delete_dependency(dep_id: str, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    dep = db.get(Dependency, dep_id)
    if not dep:
        raise HTTPException(404, "Dependency not found")
    log_change(db, user.username, f"Removed dependency {dep.name}", [{"path": f"dependencies/{dep.id}", "before": dep.name, "after": None}], use_case_ids=dep.use_case_ids or [])
    db.delete(dep)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- effort


@router.get("/effort")
def list_effort(use_case_id: str | None = None, db: Session = Depends(get_db)):
    q = db.query(EffortEntry).order_by(EffortEntry.week)
    if use_case_id:
        q = q.filter(EffortEntry.use_case_id == use_case_id)
    return [effort_dict(e) for e in q]


@router.post("/effort")
def add_effort(body: RecordCreate, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    try:
        entry, changes = records.create_effort(db, body.fields)
        log_change(db, user.username, "Added effort entry", changes, use_case_ids=[entry.use_case_id] if entry.use_case_id else [])
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return effort_dict(entry)


@router.patch("/effort/{entry_id}")
def patch_effort(entry_id: str, body: FieldsIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    entry = db.get(EffortEntry, entry_id)
    if not entry:
        raise HTTPException(404, "Entry not found")
    try:
        changes = records.update_record(db, "effort", entry, body.fields, expected_version=body.version)
        if changes:
            log_change(db, user.username, "Updated effort entry", changes, use_case_ids=[entry.use_case_id] if entry.use_case_id else [])
        db.commit()
    except ValueError as exc:
        db.rollback()
        _bad(exc)
    return effort_dict(entry)


@router.delete("/effort/{entry_id}")
def delete_effort(entry_id: str, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    entry = db.get(EffortEntry, entry_id)
    if not entry:
        raise HTTPException(404, "Entry not found")
    log_change(db, user.username, "Removed effort entry", [{"path": f"effort_entries/{entry.id}", "before": f"{entry.kind} {entry.days}d", "after": None}])
    db.delete(entry)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- views and custom fields


class ViewIn(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    config: dict[str, Any] = Field(default_factory=dict)


@router.get("/views")
def list_views(db: Session = Depends(get_db)):
    return [{"id": v.id, "name": v.name, "owner": v.owner, "config": v.config} for v in db.query(PortfolioView).order_by(PortfolioView.name)]


@router.post("/views")
def save_view(body: ViewIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    view = db.query(PortfolioView).filter(PortfolioView.name == body.name, PortfolioView.owner == user.username).first()
    if not view:
        view = PortfolioView(id=new_id(), name=body.name, owner=user.username)
        db.add(view)
    view.config = body.config
    db.commit()
    return {"id": view.id}


@router.delete("/views/{view_id}")
def delete_view(view_id: str, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    view = db.get(PortfolioView, view_id)
    if not view:
        raise HTTPException(404)
    if view.owner != user.username and user.role != "Manager":
        raise HTTPException(403, "Only the owner or a Manager can delete a view")
    db.delete(view)
    db.commit()
    return {"ok": True}


class CustomFieldIn(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    label: str = Field(min_length=1, max_length=128)
    field_type: str = "text"


@router.get("/custom-fields")
def list_custom_fields(db: Session = Depends(get_db)):
    return custom_field_defs(db)


@router.post("/custom-fields")
def add_custom_field(body: CustomFieldIn, user: CurrentUser = Depends(contributor), db: Session = Depends(get_db)):
    if body.field_type not in ("text", "number", "date"):
        raise HTTPException(400, "field_type must be text, number or date")
    if db.query(CustomFieldDef).filter(CustomFieldDef.key == body.key).first():
        raise HTTPException(409, "A custom field with that key already exists")
    db.add(CustomFieldDef(key=body.key, label=body.label, field_type=body.field_type))
    log_change(db, user.username, f"Added custom field {body.label}", [{"path": f"custom_fields/{body.key}", "before": None, "after": body.label}])
    db.commit()
    return {"ok": True}


@router.delete("/custom-fields/{key}")
def delete_custom_field(key: str, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    row = db.query(CustomFieldDef).filter(CustomFieldDef.key == key).first()
    if not row:
        raise HTTPException(404)
    for uc in db.query(UseCase).all():
        if key in (uc.custom_fields or {}):
            uc.custom_fields = {k: v for k, v in uc.custom_fields.items() if k != key}
    db.delete(row)
    log_change(db, user.username, f"Removed custom field {row.label}", [{"path": f"custom_fields/{key}", "before": row.label, "after": None}])
    db.commit()
    return {"ok": True}
