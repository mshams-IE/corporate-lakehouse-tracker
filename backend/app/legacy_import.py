from datetime import date, datetime

from sqlalchemy.orm import Session

from app.models import (
    ActionItem,
    AuditLog,
    ChecklistItem,
    ChecklistStatus,
    Dependency,
    EffortEntry,
    MeetingReview,
    Report,
    Resource,
    UseCase,
    UseCaseState,
    WorkspaceMeta,
)
from app.services.lifecycle import seed_checklist_for_use_case
from app.services.lifecycle_defaults import default_blueprint


def map_legacy_stage(status: str, stage: str, commissioned: bool) -> tuple[str, str]:
    if commissioned:
        return "Live", UseCaseState.Active.value
    if status == "Declined":
        return "Intake", UseCaseState.Rejected.value
    if status == "Deferred":
        return use_case_stage_hold(stage), UseCaseState.OnHold.value
    if status == "Qualification":
        return "Qualify", UseCaseState.Active.value
    if status == "Negotiation":
        return "Scope", UseCaseState.Active.value
    stage_map = {"Develop": "Build", "Discover": "Discover", "Design": "Design", "Deploy": "Deploy"}
    return stage_map.get(stage, stage), UseCaseState.Active.value


def use_case_stage_hold(stage: str) -> str:
    stage_map = {"Develop": "Build", "Discover": "Discover", "Design": "Design", "Deploy": "Deploy"}
    return stage_map.get(stage, "Intake")


def map_step_status(state: str) -> str:
    if state in ("Done",):
        return ChecklistStatus.Done.value
    if state in ("Not applicable",):
        return ChecklistStatus.NA.value
    return ChecklistStatus.Open.value


def import_workspace(db: Session, payload: dict, member_map: dict[str, str] | None = None) -> int:
    meta = db.query(WorkspaceMeta).first()
    if not meta:
        meta = WorkspaceMeta()
        db.add(meta)
    meta.budget_person_days = float(payload.get("budget", 260))
    if payload.get("asOf"):
        meta.as_of = date.fromisoformat(payload["asOf"][:10])
    meta.blueprint = payload.get("blueprint") or default_blueprint()
    meta.version = int(payload.get("version", 1))

    for r in payload.get("resources", []):
        db.add(
            Resource(
                id=r["id"],
                name=r["name"],
                team=r.get("team", ""),
                role_label=r.get("role", ""),
                capacity_per_week=float(r.get("capacity", 5)),
            )
        )
    db.flush()

    for c in payload.get("cases", []):
        stage, state = map_legacy_stage(c.get("status", ""), c.get("stage", "Discover"), bool(c.get("commission")))
        uc = UseCase(
            id=c["id"],
            name=c["name"],
            summary=c.get("summary", ""),
            stage=stage,
            state=state,
            priority=c.get("priority", "Medium"),
            health=c.get("health", "On track"),
            owner_id=c.get("owner") or None,
            sponsor=c.get("sponsor", ""),
            target_date=date.fromisoformat(c["target"][:10]) if c.get("target") else None,
            date_type=c.get("dateType", "Target"),
            next_milestone=c.get("next", ""),
            requested=c.get("requested", ""),
            offered=c.get("offered", ""),
            agreed=c.get("agreed", ""),
            conditions=c.get("conditions", ""),
            rank=c.get("rank"),
            architecture=c.get("architecture"),
            commission=c.get("commission"),
            illustrative=bool(c.get("illustrative")),
        )
        db.add(uc)
        db.flush()
        for i, step in enumerate(c.get("steps", [])):
            status = map_step_status(step.get("state", "Not started"))
            note = step.get("notes", "")
            if step.get("state") not in ("Done", "Not applicable") and step.get("state"):
                note = (note + "\n" if note else "") + f"Legacy state: {step.get('state')}"
            stage_name = _step_stage(step.get("title", ""))
            db.add(
                ChecklistItem(
                    use_case_id=uc.id,
                    stage=stage_name,
                    title=step.get("title", f"Step {i}"),
                    hint="",
                    status=status,
                    notes=note,
                    evidence=step.get("evidence", ""),
                    owner_id=step.get("owner") or None,
                    due=date.fromisoformat(step["due"][:10]) if step.get("due") else None,
                    sort_order=i,
                )
            )
            for task in step.get("tasks") or []:
                db.add(
                    ActionItem(
                        id=task.get("id"),
                        use_case_id=uc.id,
                        name=task.get("name", ""),
                        state=task.get("state", "Not started"),
                        owner_id=task.get("owner") or None,
                        due=date.fromisoformat(task["due"][:10]) if task.get("due") else None,
                        evidence=task.get("evidence", ""),
                    )
                )
        seed_checklist_for_use_case(db, uc)

    for b in payload.get("blockers", []):
        db.add(
            Dependency(
                id=b["id"],
                name=b["name"],
                owner_id=b.get("owner") or None,
                status=b.get("status", "Open"),
                delivery_step=b.get("step", ""),
                next_action=b.get("next", ""),
                evidence=b.get("evidence", ""),
                use_case_ids=b.get("cases") or [],
            )
        )

    for e in payload.get("entries", []):
        db.add(
            EffortEntry(
                id=e["id"],
                resource_id=e["resource"],
                use_case_id=e.get("caseId") or None,
                step=e.get("step", ""),
                week=date.fromisoformat(e["week"][:10]),
                kind=e["kind"],
                days=float(e["days"]),
                note=e.get("note", ""),
                opening=bool(e.get("opening")),
            )
        )

    for log in payload.get("audit", []):
        db.add(
            AuditLog(
                id=log.get("id"),
                at=datetime.fromisoformat(log["at"].replace("Z", "+00:00")),
                who=log.get("who", ""),
                what=log.get("what", ""),
                changes=log.get("changes") or [],
            )
        )

    for m in payload.get("meetings", []):
        db.add(
            MeetingReview(
                id=m["id"],
                name=m["name"],
                source_text=m.get("source", ""),
                mode=m.get("mode", "Local rules"),
                at=datetime.fromisoformat(m["at"].replace("Z", "+00:00")),
                items=m.get("items") or [],
            )
        )

    for r in payload.get("reports", []):
        db.add(
            Report(
                id=r["id"],
                name=r["name"],
                start=date.fromisoformat(r["start"][:10]),
                end=date.fromisoformat(r["end"][:10]),
                status=r.get("status", "Draft"),
                body=r.get("body", ""),
                refs=r.get("refs") or [],
            )
        )

    db.commit()
    return len(payload.get("cases", []))


def _step_stage(title: str) -> str:
    from app.model_legacy import CHECKLIST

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