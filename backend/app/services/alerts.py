from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import ActionItem, AlertSnooze, Dependency, EffortEntry, MeetingReview, UseCase, UseCaseState
from app.services.lifecycle import gate_errors, next_stage, suggest_health
from app.services.lifecycle_defaults import STAGE_SLA_DAYS
from app.services.lifecycle_defaults import STAGE_ORDER


def priority_score(uc: UseCase, blockers: list[Dependency]) -> int:
    pr = 6 if uc.priority == "High" else 3 if uc.priority == "Medium" else 1
    health = 4 if uc.health == "Blocked" else 2 if uc.health == "At risk" else 0
    dep = sum(len(b.use_case_ids) for b in blockers if b.status == "Open" and uc.id in (b.use_case_ids or []))
    return pr + health + dep


def _snoozed(db: Session, key: str) -> bool:
    row = db.query(AlertSnooze).filter(AlertSnooze.alert_key == key).first()
    if not row:
        return False
    if row.dismissed:
        return True
    if row.until.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc):
        return True
    return False


def compute_alerts(db: Session, settings: dict | None = None) -> list[dict]:
    settings = settings or {}
    stale_days = int(settings.get("stale_days", 14))
    today = date.today()
    cases = db.query(UseCase).filter(UseCase.state == UseCaseState.Active.value).all()
    blockers = db.query(Dependency).filter(Dependency.status != "Closed").all()
    alerts: list[dict] = []

    for uc in cases:
        updated = uc.updated_at or datetime.now(timezone.utc)
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        if (datetime.now(timezone.utc) - updated).days >= stale_days:
            key = f"stale:{uc.id}"
            if not _snoozed(db, key):
                alerts.append(
                    {
                        "key": key,
                        "severity": "medium",
                        "title": f"No update in {stale_days}+ days",
                        "use_case_id": uc.id,
                        "use_case_name": uc.name,
                        "action": "log_update",
                        "score": priority_score(uc, blockers),
                    }
                )
        if uc.target_date and uc.target_date <= today + timedelta(days=7):
            key = f"target:{uc.id}"
            if not _snoozed(db, key):
                alerts.append(
                    {
                        "key": key,
                        "severity": "high" if uc.target_date < today else "medium",
                        "title": "Target date at risk" if uc.target_date >= today else "Target overdue",
                        "use_case_id": uc.id,
                        "use_case_name": uc.name,
                        "action": "set_target",
                        "score": priority_score(uc, blockers) + 2,
                    }
                )
        if uc.stage == "Scope" and (not uc.owner_id or not uc.sponsor or not uc.agreed):
            key = f"scope:{uc.id}"
            if not _snoozed(db, key):
                alerts.append(
                    {
                        "key": key,
                        "severity": "high",
                        "title": "Scope stage missing owner, sponsor or agreed scope",
                        "use_case_id": uc.id,
                        "use_case_name": uc.name,
                        "action": "edit_scope",
                        "score": priority_score(uc, blockers) + 3,
                    }
                )
        errs = gate_errors(uc, None)
        nxt = next_stage(uc.stage)
        if nxt and not errs:
            key = f"gate:{uc.id}"
            if not _snoozed(db, key):
                alerts.append(
                    {
                        "key": key,
                        "severity": "low",
                        "title": f"Ready to advance to {nxt}",
                        "use_case_id": uc.id,
                        "use_case_name": uc.name,
                        "action": "advance",
                        "score": priority_score(uc, blockers),
                    }
                )
        sug = suggest_health(uc, today)
        if sug != uc.health:
            uc.health_suggested = sug

    for b in blockers:
        if not b.owner_id and b.use_case_ids:
            key = f"dep:{b.id}"
            if not _snoozed(db, key):
                alerts.append(
                    {
                        "key": key,
                        "severity": "high",
                        "title": f"Dependency needs owner: {b.name}",
                        "dependency_id": b.id,
                        "action": "assign_dep_owner",
                        "score": 8,
                    }
                )

    overdue = (
        db.query(ActionItem)
        .filter(ActionItem.due != None, ActionItem.due < today, ActionItem.state != "Done")  # noqa: E711
        .all()
    )
    for a in overdue:
        key = f"action:{a.id}"
        if not _snoozed(db, key):
            uc = db.query(UseCase).filter(UseCase.id == a.use_case_id).first()
            alerts.append(
                {
                    "key": key,
                    "severity": "medium",
                    "title": f"Overdue action: {a.name}",
                    "use_case_id": a.use_case_id,
                    "use_case_name": uc.name if uc else "",
                    "action_item_id": a.id,
                    "action": "edit_action",
                    "score": 5,
                }
            )

    pending_reviews = db.query(MeetingReview).all()
    for m in pending_reviews:
        pending = [i for i in (m.items or []) if i.get("decision") == "Pending"]
        if pending:
            key = f"review:{m.id}"
            if not _snoozed(db, key):
                alerts.append(
                    {
                        "key": key,
                        "severity": "medium",
                        "title": f"{len(pending)} pending standup proposals",
                        "meeting_id": m.id,
                        "action": "open_review",
                        "score": 4,
                    }
                )

    intake_old = [
        c
        for c in cases
        if c.stage == "Intake"
        and c.created_at
        and (datetime.now(timezone.utc) - (c.created_at if c.created_at.tzinfo else c.created_at.replace(tzinfo=timezone.utc))).days > 7
    ]
    if intake_old:
        key = "intake:triage"
        if not _snoozed(db, key):
            alerts.append(
                {"key": key, "severity": "low", "title": "Intake cases awaiting triage", "action": "open_portfolio", "score": 2}
            )

    meta = db.query(EffortEntry).filter(EffortEntry.kind == "Actual").all()
    used = sum(e.days for e in meta)
    planned = sum(e.days for e in db.query(EffortEntry).filter(EffortEntry.kind == "Planned").all())
    from app.models import WorkspaceMeta

    ws = db.query(WorkspaceMeta).first()
    budget = ws.budget_person_days if ws else 260
    if used + planned > budget * 0.9:
        key = "budget:burn"
        if not _snoozed(db, key):
            alerts.append(
                {
                    "key": key,
                    "severity": "high",
                    "title": "Effort budget nearly exhausted",
                    "action": "open_team",
                    "score": 7,
                }
            )

    alerts.sort(key=lambda a: -a.get("score", 0))
    return alerts