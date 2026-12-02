"""Import the previous tracker's workspace.json (idempotent: re-importing updates records by ID)."""

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.model_legacy import CHECKLIST
from app.models import (
    ActionItem,
    AuditLog,
    ChecklistItem,
    ChecklistStatus,
    DataProduct,
    Dependency,
    EffortEntry,
    MeetingReview,
    Report,
    Resource,
    UseCase,
    UseCaseState,
    UserRole,
    WorkspaceMeta,
    new_id,
)
from app.services.lifecycle import seed_checklist_for_use_case
from app.services.lifecycle_defaults import default_blueprint

ROLE_MAP = {"Viewer": "Viewer", "Engineer": "Contributor", "Reviewer": "Contributor", "Manager": "Manager"}


def unwrap(payload: dict) -> dict:
    """Accept a raw workspace, or the old /api/state style wrapper around it."""
    if "cases" in payload:
        return payload
    for key in ("workspace", "state", "data"):
        inner = payload.get(key)
        if isinstance(inner, dict) and "cases" in inner:
            return inner
    raise ValueError("This file does not look like a tracker workspace (no 'cases').")


def map_legacy_stage(status: str, stage: str, commissioned: bool) -> tuple[str, str]:
    stage_map = {"Develop": "Build", "Discover": "Discover", "Design": "Design", "Deploy": "Deploy", "Build": "Build"}
    if commissioned:
        return "Live", UseCaseState.Active.value
    if status == "Declined":
        return "Intake", UseCaseState.Rejected.value
    if status == "Deferred":
        return stage_map.get(stage, "Intake"), UseCaseState.OnHold.value
    if status == "Qualification":
        return "Qualify", UseCaseState.Active.value
    if status == "Negotiation":
        return "Scope", UseCaseState.Active.value
    return stage_map.get(stage, stage), UseCaseState.Active.value


def map_step_status(state: str) -> str:
    if state == "Done":
        return ChecklistStatus.Done.value
    if state == "Not applicable":
        return ChecklistStatus.NA.value
    return ChecklistStatus.Open.value


def _step_stage(title: str) -> str:
    try:
        i = CHECKLIST.index(title)
    except ValueError:
        return "Discover"
    if i < 4:
        return "Discover"
    if i < 9:
        return "Design"
    if i < 16:
        return "Build"
    return "Deploy"


def _d(value: Any) -> date | None:
    return date.fromisoformat(str(value)[:10]) if value else None


def _dt(value: Any) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _upsert(db: Session, model: type, ident: str, **fields: Any):
    obj = db.get(model, ident)
    if obj is None:
        obj = model(id=ident, **fields)
        db.add(obj)
    else:
        for key, value in fields.items():
            setattr(obj, key, value)
    return obj


def preview_workspace(payload: dict) -> dict:
    data = unwrap(payload)
    members = [
        {"email": m.get("email", ""), "role": m.get("role", "Viewer"), "mapped_role": ROLE_MAP.get(m.get("role", ""), "Viewer")}
        for m in data.get("members", [])
        if m.get("email")
    ]
    return {
        "cases": len(data.get("cases", [])),
        "resources": len(data.get("resources", [])),
        "entries": len(data.get("entries", [])),
        "dependencies": len(data.get("blockers", [])),
        "meetings": len(data.get("meetings", [])),
        "reports": len(data.get("reports", [])),
        "audit": len(data.get("audit", [])),
        "products": len(data.get("products") or data.get("dataProducts") or []),
        "members": members,
    }


def import_workspace(db: Session, payload: dict, member_map: dict[str, str] | None = None) -> dict:
    data = unwrap(payload)
    member_map = member_map or {}
    meta = db.query(WorkspaceMeta).first()
    if not meta:
        meta = WorkspaceMeta()
        db.add(meta)
    meta.budget_person_days = float(data.get("budget", 260))
    if data.get("asOf"):
        meta.as_of = _d(data["asOf"])
    meta.blueprint = data.get("blueprint") or default_blueprint()

    for r in data.get("resources", []):
        _upsert(
            db,
            Resource,
            r["id"],
            name=r["name"],
            team=r.get("team", ""),
            role_label=r.get("role", ""),
            capacity_per_week=float(r.get("capacity", 5)),
        )
    db.flush()

    case_ids: list[str] = []
    for c in data.get("cases", []):
        stage, state = map_legacy_stage(c.get("status", ""), c.get("stage", "Discover"), bool(c.get("commission")))
        uc = _upsert(
            db,
            UseCase,
            c["id"],
            name=c["name"],
            summary=c.get("summary", ""),
            stage=stage,
            state=state,
            priority=c.get("priority", "Medium"),
            health=c.get("health", "On track"),
            owner_id=c.get("owner") or None,
            sponsor=c.get("sponsor", ""),
            target_date=_d(c.get("target")),
            date_type=c.get("dateType", "Target"),
            next_milestone=c.get("next", ""),
            requested=c.get("requested", ""),
            offered=c.get("offered", ""),
            agreed=c.get("agreed", ""),
            conditions=c.get("conditions", ""),
            rank=c.get("rank"),
            architecture=c.get("architecture"),
            architecture_revisions=c.get("revisions") or [],
            baseline=c.get("baseline"),
            commission=c.get("commission"),
            illustrative=bool(c.get("illustrative")),
        )
        db.flush()
        case_ids.append(uc.id)
        for old in list(uc.checklist_items):
            db.delete(old)
        for old in list(uc.action_items):
            db.delete(old)
        db.flush()
        seen_titles: set[str] = set()
        for i, step in enumerate(c.get("steps", [])):
            title = step.get("title") or f"Step {i}"
            if title in seen_titles:
                continue
            seen_titles.add(title)
            note = step.get("notes", "")
            legacy_state = step.get("state")
            if legacy_state and legacy_state not in ("Done", "Not applicable", "Not started"):
                note = (note + "\n" if note else "") + f"Legacy state: {legacy_state}"
            item_id = new_id()
            db.add(
                ChecklistItem(
                    id=item_id,
                    use_case_id=uc.id,
                    stage=_step_stage(title),
                    title=title,
                    status=map_step_status(legacy_state or "Not started"),
                    notes=note,
                    evidence=step.get("evidence", ""),
                    owner_id=step.get("owner") or None,
                    due=_d(step.get("due")),
                    sort_order=i,
                )
            )
            for task in step.get("tasks") or []:
                db.add(
                    ActionItem(
                        id=task.get("id") or new_id(),
                        use_case_id=uc.id,
                        checklist_item_id=item_id,
                        name=task.get("name", ""),
                        state=task.get("state", "Not started"),
                        owner_id=task.get("owner") or None,
                        due=_d(task.get("due")),
                        evidence=task.get("evidence", ""),
                    )
                )
        db.flush()
        seed_checklist_for_use_case(db, uc)

    for b in data.get("blockers", []):
        _upsert(
            db,
            Dependency,
            b["id"],
            name=b["name"],
            owner_id=b.get("owner") or None,
            status=b.get("status", "Open"),
            delivery_step=b.get("step", ""),
            next_action=b.get("next", ""),
            evidence=b.get("evidence", ""),
            use_case_ids=b.get("cases") or [],
        )

    for e in data.get("entries", []):
        _upsert(
            db,
            EffortEntry,
            e["id"],
            resource_id=e["resource"],
            use_case_id=e.get("caseId") or None,
            step=e.get("step", ""),
            week=_d(e["week"]),
            kind=e["kind"],
            days=float(e["days"]),
            note=e.get("note", ""),
            opening=bool(e.get("opening")),
        )

    for log in data.get("audit", []):
        ident = log.get("id") or new_id()
        changes = log.get("changes") or []
        ids = sorted({str(ch.get("path", "")).split("/")[1] for ch in changes if str(ch.get("path", "")).startswith("cases/")})
        _upsert(db, AuditLog, ident, at=_dt(log.get("at")), who=log.get("who", ""), what=log.get("what", ""), use_case_ids=ids, changes=changes)

    for m in data.get("meetings", []):
        _upsert(
            db,
            MeetingReview,
            m["id"],
            name=m["name"],
            source_text=m.get("source", ""),
            mode=m.get("mode", "Local rules"),
            at=_dt(m.get("at")),
            items=m.get("items") or [],
        )

    for r in data.get("reports", []):
        legacy_status = r.get("status", "Draft")
        status = "SteerCo" if legacy_status in ("Final", "Reviewed") and "steer" in r.get("name", "").lower() else (
            "Reviewed" if legacy_status in ("Final", "Reviewed") else "Draft"
        )
        _upsert(
            db,
            Report,
            r["id"],
            name=r["name"],
            start=_d(r["start"]),
            end=_d(r["end"]),
            status=status,
            kind="steerco" if "steer" in r.get("name", "").lower() else "weekly",
            body=r.get("body", ""),
            refs=r.get("refs") or [],
        )

    for p in data.get("products") or data.get("dataProducts") or []:
        _upsert(
            db,
            DataProduct,
            p.get("id") or new_id(),
            title=p.get("title", ""),
            evidence=p.get("evidence", ""),
            action=p.get("action", ""),
            grain=p.get("grain", ""),
            sources=p.get("sources", ""),
            contract=p.get("contract", ""),
            use_case_ids=p.get("caseIds") or p.get("cases") or [],
            shortlisted=True,
        )

    mapped_members = 0
    unmapped: list[str] = []
    for m in data.get("members", []):
        email = m.get("email", "")
        username = (member_map.get(email) or "").strip()
        if not username:
            if email:
                unmapped.append(email)
            continue
        row = db.query(UserRole).filter(UserRole.username == username).first()
        if not row:
            row = UserRole(username=username)
            db.add(row)
        row.role = ROLE_MAP.get(m.get("role", ""), "Viewer")
        row.email = email
        mapped_members += 1

    db.commit()
    return {"imported": len(case_ids), "members_mapped": mapped_members, "members_unmapped": unmapped}
