from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.models import (
    ActionItem,
    AlertSnooze,
    ChecklistItem,
    Dependency,
    EffortEntry,
    MeetingReview,
    Resource,
    UseCase,
    UseCaseState,
    WorkspaceMeta,
)
from app.services.lifecycle import (
    aware,
    build_health_context,
    days_in_stage,
    gate_errors,
    next_stage,
    now_utc,
    suggest_health,
)
from app.services.records import monday

SEVERITY_BASE = {"high": 10, "medium": 5, "low": 2}


def priority_score(uc: UseCase, blockers: list[Dependency]) -> int:
    pr = 6 if uc.priority == "High" else 3 if uc.priority == "Medium" else 1
    health = 4 if uc.health == "Blocked" else 2 if uc.health == "At risk" else 0
    dep = sum(len(b.use_case_ids) for b in blockers if b.status != "Closed" and uc.id in (b.use_case_ids or []))
    return pr + health + dep


def _snooze_map(db: Session, now: datetime) -> set[str]:
    hidden: set[str] = set()
    for row in db.query(AlertSnooze).all():
        if row.dismissed or aware(row.until) > now:
            hidden.add(row.alert_key)
    return hidden


def compute_alerts(db: Session, today: date | None = None, now: datetime | None = None, include_snoozed: bool = False) -> list[dict]:
    """Read-only: ranks everything that needs the manager's attention."""
    now = now or now_utc()
    today = today or now.date()
    ctx = build_health_context(db, today, now)
    th = ctx.thresholds
    hidden = set() if include_snoozed else _snooze_map(db, now)
    people = {r.id: r.name for r in db.query(Resource).all()}
    all_deps = db.query(Dependency).filter(Dependency.status != "Closed").all()
    cases = db.query(UseCase).filter(UseCase.state == UseCaseState.Active.value).all()
    names = {c.id: c.name for c in db.query(UseCase).all()}
    alerts: list[dict] = []

    def add(key: str, rule: str, severity: str, title: str, *, detail: str = "", uc: UseCase | None = None, ids: list[str] | None = None, bonus: int = 0, fix: dict | None = None, **extra):
        if key in hidden:
            return
        affected = ids if ids is not None else ([uc.id] if uc else [])
        score = SEVERITY_BASE[severity] + (priority_score(uc, all_deps) if uc else 0) + len(affected) + bonus
        alerts.append(
            {
                "key": key,
                "rule": rule,
                "severity": severity,
                "title": title,
                "detail": detail,
                "use_case_id": uc.id if uc else (affected[0] if len(affected) == 1 else None),
                "use_case_name": uc.name if uc else (names.get(affected[0]) if len(affected) == 1 else ""),
                "use_case_ids": affected,
                "score": score,
                "fix": fix or {"type": "open", "route": f"/use-cases/{uc.id}" if uc else "/portfolio"},
                **extra,
            }
        )

    for uc in cases:
        updated = aware(uc.updated_at)
        if updated and uc.stage != "Live" and (now - updated).days >= th["stale_days"]:
            add(f"stale:{uc.id}", "stale_update", "medium", f"{uc.name}: no update in {(now - updated).days} days", detail="Log a status update or snooze.", uc=uc, fix={"type": "log_update", "use_case_id": uc.id})
        if uc.target_date:
            if uc.target_date < today:
                add(f"target:{uc.id}", "target_overdue", "high", f"{uc.name}: target date passed {(today - uc.target_date).days} days ago", detail="Set a new date or record why it slipped.", uc=uc, fix={"type": "set_date", "use_case_id": uc.id, "field": "target_date"})
            elif uc.target_date <= today + timedelta(days=th["target_warning_days"]):
                add(f"target:{uc.id}", "target_at_risk", "medium", f"{uc.name}: target date in {(uc.target_date - today).days} days", detail=f"Currently in {uc.stage}.", uc=uc, fix={"type": "set_date", "use_case_id": uc.id, "field": "target_date"})
        sla = ctx.sla.get(uc.stage)
        in_stage = days_in_stage(uc, now)
        if sla and in_stage > sla:
            add(f"sla:{uc.id}:{uc.stage}", "sla_breach", "medium", f"{uc.name}: {in_stage} days in {uc.stage} (SLA {sla})", uc=uc, fix={"type": "open", "route": f"/use-cases/{uc.id}"})
        stage_order = ["Intake", "Qualify", "Scope"]
        if uc.stage not in stage_order:
            missing = [label for label, ok in (("owner", uc.owner_id), ("sponsor", uc.sponsor), ("target date", uc.target_date)) if not ok]
            if missing:
                fix_type = "set_owner" if "owner" in missing else "edit_fields"
                add(f"missing:{uc.id}", "missing_fields", "high", f"{uc.name}: missing {', '.join(missing)}", detail="Required once a use case is past Scope.", uc=uc, fix={"type": fix_type, "use_case_id": uc.id, "fields": missing})
        elif uc.stage == "Scope":
            missing = [label for label, ok in (("owner", uc.owner_id), ("sponsor", uc.sponsor), ("agreed scope", uc.agreed), ("target date", uc.target_date)) if not ok]
            if missing:
                add(f"missing:{uc.id}", "missing_fields", "high", f"{uc.name}: Scope needs {', '.join(missing)}", uc=uc, fix={"type": "set_owner" if "owner" in missing else "edit_fields", "use_case_id": uc.id, "fields": missing})
        nxt = next_stage(db, uc.stage)
        if nxt and not gate_errors(db, uc) and uc.stage not in ("Intake",):
            add(f"gate:{uc.id}:{uc.stage}", "gate_ready", "low", f"{uc.name}: ready to advance to {nxt}", uc=uc, fix={"type": "advance", "use_case_id": uc.id, "to": nxt})
        if uc.stage == "Live" and in_stage > th["value_checkin_days"]:
            pending = db.query(ChecklistItem).filter_by(use_case_id=uc.id, stage="Live", title="Value check-in", status="Open").first()
            if pending:
                add(f"value:{uc.id}", "value_checkin", "medium", f"{uc.name}: value check-in due ({in_stage} days live)", detail="Confirm delivered value with the sponsor.", uc=uc, fix={"type": "open", "route": f"/use-cases/{uc.id}"})

    for dep in all_deps:
        if not dep.use_case_ids:
            continue
        age = (now - (aware(dep.opened_at) or now)).days
        if not dep.owner_id:
            add(f"dep-owner:{dep.id}", "dependency_owner", "high", f"Dependency has no owner: {dep.name}", detail=dep.next_action, ids=list(dep.use_case_ids), dependency_id=dep.id, fix={"type": "assign_dep_owner", "dependency_id": dep.id})
        elif age > th["dependency_age_days"]:
            add(f"dep-age:{dep.id}", "dependency_aging", "medium", f"Dependency open {age} days: {dep.name}", detail=f"Owner: {people.get(dep.owner_id, '')}", ids=list(dep.use_case_ids), dependency_id=dep.id, fix={"type": "open", "route": "/portfolio"})

    overdue_by_owner: dict[str, list[ActionItem]] = {}
    for action in db.query(ActionItem).filter(ActionItem.due.is_not(None), ActionItem.due < today, ActionItem.state.notin_(["Done", "Not applicable"])):
        overdue_by_owner.setdefault(action.owner_id or "", []).append(action)
    for owner_id, items in overdue_by_owner.items():
        who = people.get(owner_id, "Unassigned")
        ids = list(dict.fromkeys(a.use_case_id for a in items))
        add(f"actions:{owner_id or 'none'}", "overdue_actions", "medium", f"{len(items)} overdue action(s) for {who}", detail="; ".join(a.name for a in items[:3]), ids=ids, owner_id=owner_id or None, action_ids=[a.id for a in items], bonus=len(items), fix={"type": "nudge", "owner_id": owner_id or None})

    this_week = monday(today)
    weeks = [this_week + timedelta(weeks=i) for i in range(int(th["capacity_weeks"]))]
    load: dict[tuple[str, date], float] = {}
    for e in db.query(EffortEntry).filter(EffortEntry.kind == "Planned", EffortEntry.week >= weeks[0], EffortEntry.week <= weeks[-1]):
        load[(e.resource_id, e.week)] = load.get((e.resource_id, e.week), 0) + e.days
    for r in db.query(Resource).all():
        over = [(w, load.get((r.id, w), 0)) for w in weeks if load.get((r.id, w), 0) > r.capacity_per_week]
        if over:
            week, days = max(over, key=lambda x: x[1])
            add(f"capacity:{r.id}", "capacity_over", "medium", f"{r.name} is overcommitted in {len(over)} of the next {len(weeks)} weeks", detail=f"Peak: {days:.0f} planned days against {r.capacity_per_week:.0f} in the week of {week.isoformat()}.", ids=[], bonus=len(over), fix={"type": "open", "route": "/team"})

    ws = db.query(WorkspaceMeta).first()
    budget = ws.budget_person_days if ws else 260
    entries = db.query(EffortEntry).all()
    used = sum(e.days for e in entries if e.kind == "Actual")
    planned = sum(e.days for e in entries if e.kind == "Planned")
    if budget and (used + planned) >= budget * th["budget_alert_pct"] / 100:
        add("budget:burn", "budget_burn", "high", f"Budget: {used + planned:.0f} of {budget:.0f} person-days used or planned", detail=f"{budget - used:.0f} remain after actuals; {budget - used - planned:.0f} unplanned.", ids=[], bonus=3, fix={"type": "open", "route": "/team"})

    intake_old = [c for c in cases if c.stage == "Intake" and c.created_at and (now - aware(c.created_at)).days > th["intake_days"]]
    if intake_old:
        add("intake:triage", "intake_triage", "low", f"{len(intake_old)} intake use case(s) waiting for triage", detail=", ".join(c.name for c in intake_old[:3]), ids=[c.id for c in intake_old], fix={"type": "open", "route": "/portfolio"})

    for m in db.query(MeetingReview).all():
        pending = [i for i in (m.items or []) if i.get("decision", "Pending") == "Pending"]
        if pending:
            add(f"review:{m.id}", "pending_review", "medium", f"{len(pending)} proposed update(s) waiting for review: {m.name}", ids=[], meeting_id=m.id, bonus=2, fix={"type": "review", "meeting_id": m.id})

    alerts.sort(key=lambda a: -a["score"])
    return alerts


def health_suggestions(db: Session, today: date | None = None, now: datetime | None = None) -> dict[str, dict]:
    ctx = build_health_context(db, today, now)
    out = {}
    for c in db.query(UseCase).all():
        health, reasons = suggest_health(c, ctx)
        out[c.id] = {"health": health, "reasons": reasons}
    return out
