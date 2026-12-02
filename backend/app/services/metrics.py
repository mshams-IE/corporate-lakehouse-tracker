from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.models import AuditLog, Dependency, EffortEntry, Report, Snapshot, UseCase, UseCaseState, WorkspaceMeta
from app.services.lifecycle_defaults import STAGE_ORDER


def effort_totals(db: Session) -> dict:
    ws = db.query(WorkspaceMeta).first()
    budget = ws.budget_person_days if ws else 260
    entries = db.query(EffortEntry).all()
    used = sum(e.days for e in entries if e.kind == "Actual")
    planned = sum(e.days for e in entries if e.kind == "Planned")
    return {"budget": budget, "used": used, "planned": planned, "balance": budget - used, "headroom": budget - used - planned}


def pipeline_counts(db: Session) -> dict:
    cases = db.query(UseCase).all()
    counts = {s: 0 for s in STAGE_ORDER}
    counts["On hold"] = 0
    counts["Rejected"] = 0
    for c in cases:
        if c.state == UseCaseState.OnHold.value:
            counts["On hold"] += 1
        elif c.state == UseCaseState.Rejected.value:
            counts["Rejected"] += 1
        else:
            counts[c.stage] = counts.get(c.stage, 0) + 1
    return counts


def latest_steerco(db: Session) -> Report | None:
    reports = (
        db.query(Report)
        .filter(Report.status.in_(["Final", "Reviewed"]))
        .order_by(Report.end.desc())
        .all()
    )
    return reports[0] if reports else None


def changes_since_steerco(db: Session) -> list[dict]:
    baseline = latest_steerco(db)
    if not baseline:
        return []
    cutoff = datetime.combine(baseline.end, datetime.max.time())
    logs = db.query(AuditLog).filter(AuditLog.at > cutoff).order_by(AuditLog.at.desc()).all()
    return [{"id": l.id, "at": l.at.isoformat(), "what": l.what, "items": l.changes[:5]} for l in logs]


def record_snapshot(db: Session) -> None:
    metrics = {
        "effort": effort_totals(db),
        "pipeline": pipeline_counts(db),
        "use_case_count": db.query(UseCase).count(),
        "open_dependencies": db.query(Dependency).filter(Dependency.status != "Closed").count(),
    }
    db.add(Snapshot(metrics=metrics))
    db.commit()


def today_kpis(db: Session) -> dict:
    cases = db.query(UseCase).filter(UseCase.state == UseCaseState.Active.value).all()
    at_risk = sum(1 for c in cases if c.health in ("At risk", "Blocked"))
    snapshots = db.query(Snapshot).order_by(Snapshot.taken_at.desc()).limit(2).all()
    trend = {}
    if len(snapshots) >= 2:
        prev, curr = snapshots[1].metrics, snapshots[0].metrics
        for key in ("used", "balance"):
            if key in prev.get("effort", {}) and key in curr.get("effort", {}):
                trend[key] = curr["effort"][key] - prev["effort"][key]
    upcoming = [c for c in cases if c.target_date and c.target_date <= date.today() + timedelta(days=14)]
    return {
        "effort": effort_totals(db),
        "pipeline": pipeline_counts(db),
        "active": len(cases),
        "at_risk": at_risk,
        "trend": trend,
        "upcoming_targets": [{"id": c.id, "name": c.name, "target": c.target_date.isoformat()} for c in upcoming[:10]],
    }


def local_executive_brief(db: Session) -> dict:
    kpis = today_kpis(db)
    deps = db.query(Dependency).filter(Dependency.status != "Closed").first()
    lines = [
        {"text": f"{kpis['active']} active use cases; {kpis['at_risk']} at risk or blocked.", "source": "registry"},
        {
            "text": (deps.next_action or deps.name) if deps else "No open dependencies recorded.",
            "source": f"dependency/{deps.id}" if deps else "registry",
        },
        {
            "text": f"{kpis['effort']['balance']:.0f} person-days remain in the approved budget.",
            "source": "effort",
        },
    ]
    return {"headline": "Delivery at a glance", "lines": lines, "mode": "records"}