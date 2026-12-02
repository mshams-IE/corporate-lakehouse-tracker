"""Read models used by the API and by AI grounding."""

from datetime import date, datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import (
    ActionItem,
    AuditLog,
    ChecklistItem,
    CustomFieldDef,
    Dependency,
    EffortEntry,
    Resource,
    UseCase,
)
from app.services.lifecycle import (
    aware,
    build_health_context,
    days_in_stage,
    gate_errors,
    next_stage,
    stage_rows,
    suggest_health,
)


def iso(value: date | datetime | None) -> str | None:
    return value.isoformat() if value else None


def portfolio_rows(db: Session, today: date | None = None) -> list[dict]:
    ctx = build_health_context(db, today)
    people = {r.id: r.name for r in db.query(Resource).all()}
    totals: dict[str, int] = {}
    done: dict[str, int] = {}
    for case_id, status, count in db.query(ChecklistItem.use_case_id, ChecklistItem.status, func.count()).group_by(ChecklistItem.use_case_id, ChecklistItem.status):
        totals[case_id] = totals.get(case_id, 0) + count
        if status in ("Done", "N/A"):
            done[case_id] = done.get(case_id, 0) + count
    rows = []
    for c in db.query(UseCase).order_by(UseCase.rank.is_(None), UseCase.rank, UseCase.name).all():
        suggested, reasons = suggest_health(c, ctx)
        sla = ctx.sla.get(c.stage)
        in_stage = days_in_stage(c, ctx.now)
        rows.append(
            {
                "id": c.id,
                "name": c.name,
                "summary": c.summary,
                "stage": c.stage,
                "state": c.state,
                "priority": c.priority,
                "health": c.health,
                "health_suggested": suggested,
                "health_reasons": reasons,
                "owner_id": c.owner_id,
                "owner_name": people.get(c.owner_id or "", ""),
                "sponsor": c.sponsor,
                "target_date": iso(c.target_date),
                "date_type": c.date_type,
                "next_milestone": c.next_milestone,
                "rank": c.rank,
                "days_in_stage": in_stage,
                "sla_days": sla,
                "sla_breached": bool(sla and in_stage > sla and c.state == "Active"),
                "progress_done": done.get(c.id, 0),
                "progress_total": totals.get(c.id, 0),
                "open_dependencies": len([d for d in ctx.open_deps.get(c.id, [])]),
                "custom_fields": c.custom_fields or {},
                "version": c.version,
                "updated_at": iso(c.updated_at),
                "created_at": iso(c.created_at),
            }
        )
    return rows


def use_case_dict(c: UseCase) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "summary": c.summary,
        "stage": c.stage,
        "state": c.state,
        "state_reason": c.state_reason,
        "priority": c.priority,
        "health": c.health,
        "owner_id": c.owner_id,
        "sponsor": c.sponsor,
        "target_date": iso(c.target_date),
        "date_type": c.date_type,
        "next_milestone": c.next_milestone,
        "requested": c.requested,
        "offered": c.offered,
        "agreed": c.agreed,
        "conditions": c.conditions,
        "rank": c.rank,
        "custom_fields": c.custom_fields or {},
        "commission": c.commission,
        "has_architecture": bool(c.architecture),
        "version": c.version,
        "stage_entered_at": iso(aware(c.stage_entered_at)),
        "created_at": iso(c.created_at),
        "updated_at": iso(c.updated_at),
    }


def checklist_dict(i: ChecklistItem) -> dict:
    return {
        "id": i.id,
        "use_case_id": i.use_case_id,
        "stage": i.stage,
        "title": i.title,
        "hint": i.hint,
        "status": i.status,
        "notes": i.notes,
        "evidence": i.evidence,
        "owner_id": i.owner_id,
        "due": iso(i.due),
        "sort_order": i.sort_order,
    }


def action_dict(a: ActionItem) -> dict:
    return {
        "id": a.id,
        "use_case_id": a.use_case_id,
        "checklist_item_id": a.checklist_item_id,
        "name": a.name,
        "state": a.state,
        "owner_id": a.owner_id,
        "due": iso(a.due),
        "evidence": a.evidence,
        "version": a.version,
    }


def dependency_dict(d: Dependency) -> dict:
    return {
        "id": d.id,
        "name": d.name,
        "owner_id": d.owner_id,
        "status": d.status,
        "delivery_step": d.delivery_step,
        "next_action": d.next_action,
        "evidence": d.evidence,
        "use_case_ids": d.use_case_ids or [],
        "opened_at": iso(aware(d.opened_at)),
        "version": d.version,
    }


def effort_dict(e: EffortEntry) -> dict:
    return {
        "id": e.id,
        "resource_id": e.resource_id,
        "use_case_id": e.use_case_id,
        "step": e.step,
        "week": iso(e.week),
        "kind": e.kind,
        "days": e.days,
        "note": e.note,
        "opening": e.opening,
        "version": e.version,
    }


def use_case_detail(db: Session, c: UseCase, today: date | None = None) -> dict:
    ctx = build_health_context(db, today)
    suggested, reasons = suggest_health(c, ctx)
    stages = stage_rows(db)
    logs = [
        l
        for l in db.query(AuditLog).order_by(AuditLog.at.desc()).limit(600)
        if c.id in (l.use_case_ids or [])
    ][:60]
    checklist = sorted(c.checklist_items, key=lambda x: (x.stage, x.sort_order))
    deps = [d for d in db.query(Dependency).all() if c.id in (d.use_case_ids or [])]
    return {
        "use_case": use_case_dict(c),
        "checklist": [checklist_dict(i) for i in checklist],
        "actions": [action_dict(a) for a in db.query(ActionItem).filter(ActionItem.use_case_id == c.id).order_by(ActionItem.due)],
        "dependencies": [dependency_dict(d) for d in deps],
        "effort": [effort_dict(e) for e in db.query(EffortEntry).filter(EffortEntry.use_case_id == c.id).order_by(EffortEntry.week)],
        "activity": [
            {"id": l.id, "at": iso(aware(l.at)), "who": l.who, "what": l.what, "reason": l.reason, "changes": [ch for ch in (l.changes or []) if f"/{c.id}" in str(ch.get("path", "")) or True][:8]}
            for l in logs
        ],
        "gate_errors": gate_errors(db, c),
        "health_suggestion": {"health": suggested, "reasons": reasons},
        "stages": [{"name": s.name, "sla_days": s.sla_days, "required_exit_fields": s.required_exit_fields} for s in stages],
        "next_stage": next_stage(db, c.stage),
        "days_in_stage": days_in_stage(c, ctx.now),
        "sla_days": ctx.sla.get(c.stage),
    }


def custom_field_defs(db: Session) -> list[dict]:
    return [{"id": f.id, "key": f.key, "label": f.label, "field_type": f.field_type} for f in db.query(CustomFieldDef).order_by(CustomFieldDef.label)]
