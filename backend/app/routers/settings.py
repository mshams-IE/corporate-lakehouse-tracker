import tempfile
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.ai.inference import InferenceError, complete, connection_info
from app.auth import CurrentUser, get_current_user, manager
from app.config import get_settings
from app.database import get_db
from app.demo import is_demo_workspace, load_demo
from app.models import (
    ActionItem,
    AdvisoryCache,
    AlertSnooze,
    AuditLog,
    ChecklistItem,
    DataProduct,
    Dependency,
    EffortEntry,
    LifecycleStage,
    MeetingReview,
    PortfolioView,
    Report,
    ReportTemplate,
    Resource,
    Role,
    Snapshot,
    UserRole,
    WorkspaceMeta,
)
from app.services.audit import log_change
from app.services.backup import make_backup
from app.services.lifecycle import get_thresholds, seed_checklist_for_use_case, stage_rows
from app.services.lifecycle_defaults import DEFAULT_THRESHOLDS, FIELD_LABELS
from app.models import UseCase

router = APIRouter()

EXIT_FIELD_CHOICES = ["summary", "owner_id", "sponsor", "agreed", "target_date", "commission", "next_milestone", "requested", "offered", "conditions"]


@router.get("/state")
def get_state(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    ws = db.query(WorkspaceMeta).first()
    return {
        "user": user.username,
        "role": user.role,
        "ai": connection_info(),
        "budget": ws.budget_person_days if ws else 260,
        "as_of": ws.as_of.isoformat() if ws and ws.as_of else date.today().isoformat(),
        "dev_mode": get_settings().tracker_dev_mode,
        "has_data": db.query(UseCase.id).first() is not None,
        "is_demo": is_demo_workspace(db),
    }


@router.get("/settings")
def get_settings_view(db: Session = Depends(get_db)):
    ws = db.query(WorkspaceMeta).first()
    return {
        "stages": [
            {"name": s.name, "sort_order": s.sort_order, "sla_days": s.sla_days, "required_exit_fields": s.required_exit_fields, "checklist_template": s.checklist_template}
            for s in stage_rows(db)
        ],
        "exit_field_choices": [{"value": f, "label": FIELD_LABELS.get(f, f.replace("_", " ").title())} for f in EXIT_FIELD_CHOICES],
        "thresholds": get_thresholds(db),
        "threshold_defaults": DEFAULT_THRESHOLDS,
        "budget": ws.budget_person_days if ws else 260,
        "blueprint": ws.blueprint if ws else {},
        "members": [{"username": m.username, "role": m.role, "email": m.email or ""} for m in db.query(UserRole).order_by(UserRole.username)],
        "managers": sorted(get_settings().manager_set),
        "ai": connection_info(),
    }


class StageIn(BaseModel):
    sla_days: int | None = Field(default=None, ge=1, le=730)
    required_exit_fields: list[str] = Field(default_factory=list)
    checklist_template: list[dict[str, str]] = Field(default_factory=list)
    apply_to_existing: bool = False


@router.put("/settings/stages/{name}")
def update_stage(name: str, body: StageIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    row = db.query(LifecycleStage).filter(LifecycleStage.name == name).first()
    if not row:
        raise HTTPException(404, "Unknown stage")
    bad = [f for f in body.required_exit_fields if f not in EXIT_FIELD_CHOICES]
    if bad:
        raise HTTPException(400, f"Unknown exit fields: {', '.join(bad)}")
    template = []
    seen: set[str] = set()
    for item in body.checklist_template:
        title = (item.get("title") or "").strip()
        if title and title not in seen:
            seen.add(title)
            template.append({"title": title[:256], "hint": (item.get("hint") or "")[:1000]})
    before = {"sla_days": row.sla_days, "required_exit_fields": row.required_exit_fields, "items": len(row.checklist_template or [])}
    row.sla_days = body.sla_days
    row.required_exit_fields = body.required_exit_fields
    row.checklist_template = template
    added = 0
    if body.apply_to_existing:
        db.flush()
        for uc in db.query(UseCase).all():
            added += seed_checklist_for_use_case(db, uc)
    log_change(db, user.username, f"Updated stage {name}", [{"path": f"stages/{name}", "before": before, "after": {"sla_days": row.sla_days, "required_exit_fields": row.required_exit_fields, "items": len(template)}}])
    db.commit()
    return {"ok": True, "items_added": added}


class ThresholdsIn(BaseModel):
    thresholds: dict[str, float]


@router.put("/settings/thresholds")
def update_thresholds(body: ThresholdsIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    unknown = [k for k in body.thresholds if k not in DEFAULT_THRESHOLDS]
    if unknown:
        raise HTTPException(400, f"Unknown thresholds: {', '.join(unknown)}")
    if any(v < 0 or v > 3650 for v in body.thresholds.values()):
        raise HTTPException(400, "Thresholds must be between 0 and 3650")
    ws = db.query(WorkspaceMeta).first()
    settings = dict(ws.settings or {})
    settings["thresholds"] = {**get_thresholds(db), **body.thresholds}
    ws.settings = settings
    log_change(db, user.username, "Updated alert thresholds", [{"path": "settings/thresholds", "before": None, "after": body.thresholds}])
    db.commit()
    return {"thresholds": get_thresholds(db)}


class BudgetIn(BaseModel):
    budget: float = Field(ge=0, le=100000)


@router.put("/settings/budget")
def update_budget(body: BudgetIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    ws = db.query(WorkspaceMeta).first()
    before = ws.budget_person_days
    ws.budget_person_days = body.budget
    log_change(db, user.username, "Updated person-day budget", [{"path": "settings/budget", "before": before, "after": body.budget}])
    db.commit()
    return {"budget": ws.budget_person_days}


class BlueprintIn(BaseModel):
    blueprint: dict[str, Any]


@router.put("/settings/blueprint")
def update_blueprint(body: BlueprintIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    if not isinstance(body.blueprint.get("groups"), list):
        raise HTTPException(400, "A blueprint needs a list of groups")
    ws = db.query(WorkspaceMeta).first()
    ws.blueprint = body.blueprint
    log_change(db, user.username, "Updated reference blueprint", [{"path": "settings/blueprint", "before": None, "after": body.blueprint.get("name")}])
    db.commit()
    return {"ok": True}


class MemberIn(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    role: str
    email: str = ""


@router.put("/settings/members")
def set_member(body: MemberIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    if body.role not in [r.value for r in Role]:
        raise HTTPException(400, "Role must be Viewer, Contributor or Manager")
    name = body.username.strip()
    row = db.query(UserRole).filter(UserRole.username == name).first()
    before = row.role if row else None
    if not row:
        row = UserRole(username=name)
        db.add(row)
    row.role = body.role
    row.email = body.email
    log_change(db, user.username, f"Set role for {name}", [{"path": f"members/{name}", "before": before, "after": body.role}])
    db.commit()
    return {"ok": True, "note": "Usernames in TRACKER_MANAGERS are always Managers." if name.lower() in get_settings().manager_set else ""}


@router.delete("/settings/members/{username}")
def delete_member(username: str, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    row = db.query(UserRole).filter(UserRole.username == username).first()
    if not row:
        raise HTTPException(404)
    db.delete(row)
    log_change(db, user.username, f"Removed role override for {username}", [{"path": f"members/{username}", "before": row.role, "after": None}])
    db.commit()
    return {"ok": True}


@router.post("/settings/demo")
def load_demo_data(user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    if not load_demo(db):
        raise HTTPException(409, "The workspace already has use cases. Demo data only loads into an empty workspace.")
    return {"ok": True}


WORKSPACE_RECORDS = (
    EffortEntry,
    ActionItem,
    ChecklistItem,
    Dependency,
    Report,
    ReportTemplate,
    MeetingReview,
    Snapshot,
    DataProduct,
    AdvisoryCache,
    AlertSnooze,
    PortfolioView,
    UseCase,
    Resource,
    AuditLog,
)


class ClearIn(BaseModel):
    confirm: str


def _purge_workspace_records(db: Session) -> None:
    for model in WORKSPACE_RECORDS:
        db.query(model).delete(synchronize_session=False)


@router.post("/settings/clear-demo")
def clear_demo_data(user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    """Remove the sample pack only. Refused if any record was added or removed compared with a fresh demo load."""
    if not is_demo_workspace(db):
        raise HTTPException(
            409,
            "This workspace is not the unchanged demo pack (extra or missing use cases, or team changes). Use Clear workspace if you want to remove everything.",
        )
    _purge_workspace_records(db)
    log_change(db, user.username, "Cleared demo data", [])
    db.commit()
    return {"ok": True}


@router.post("/settings/clear-workspace")
def clear_workspace(body: ClearIn, user: CurrentUser = Depends(manager), db: Session = Depends(get_db)):
    """Remove every record (use cases, team, effort, reports, templates, history). Lifecycle, roles, blueprint and custom field definitions stay."""
    if body.confirm != "CLEAR":
        raise HTTPException(400, "Type CLEAR to confirm.")
    _purge_workspace_records(db)
    log_change(db, user.username, "Cleared the workspace: all use cases, team, effort, reports, templates and history removed", [])
    db.commit()
    return {"ok": True}


@router.get("/settings/backup")
def download_backup(user: CurrentUser = Depends(manager)):
    tmp = Path(tempfile.mkdtemp()) / f"tracker-backup-{date.today().isoformat()}.db"
    try:
        make_backup(tmp)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc))
    return FileResponse(tmp, filename=tmp.name, media_type="application/octet-stream", background=BackgroundTask(lambda: (tmp.unlink(missing_ok=True), tmp.parent.rmdir())))


@router.get("/ai/status")
def ai_status():
    return connection_info()


@router.post("/ai/test")
async def ai_test(user: CurrentUser = Depends(manager)):
    info = connection_info()
    if not info["configured"]:
        raise HTTPException(400, "Set CAII_BASE_URL and CAII_MODEL in the project environment variables.")
    try:
        text = await complete([{"role": "user", "content": "Reply with the single word OK."}], max_tokens=16)
    except InferenceError as exc:
        raise HTTPException(exc.status, str(exc))
    structured = False
    try:
        from pydantic import BaseModel as _B

        class Ping(_B):
            ok: bool

        from app.ai.inference import complete_json

        result = await complete_json([{"role": "user", "content": 'Return {"ok": true}.'}], Ping, max_tokens=32)
        structured = bool(result.ok)
    except InferenceError:
        structured = False
    return {"ok": True, "text": text, "structured_output": structured, **info}
