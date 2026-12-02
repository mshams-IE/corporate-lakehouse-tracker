from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import (
    ActionItem,
    AuditLog,
    ChecklistItem,
    Dependency,
    EffortEntry,
    Report,
    Resource,
    Snapshot,
    UseCase,
    UseCaseState,
    WorkspaceMeta,
)
from app.services.lifecycle import build_health_context, days_in_stage, now_utc, stage_names, suggest_health


def effort_totals(db: Session) -> dict:
    ws = db.query(WorkspaceMeta).first()
    budget = ws.budget_person_days if ws else 260
    entries = db.query(EffortEntry).all()
    used = sum(e.days for e in entries if e.kind == "Actual")
    planned = sum(e.days for e in entries if e.kind == "Planned")
    return {"budget": budget, "used": used, "planned": planned, "balance": budget - used, "headroom": budget - used - planned}


def pipeline_counts(db: Session) -> dict:
    counts = {s: 0 for s in stage_names(db)}
    counts["On hold"] = 0
    counts["Rejected"] = 0
    for c in db.query(UseCase).all():
        if c.state == UseCaseState.OnHold.value:
            counts["On hold"] += 1
        elif c.state == UseCaseState.Rejected.value:
            counts["Rejected"] += 1
        else:
            counts[c.stage] = counts.get(c.stage, 0) + 1
    return counts


def build_metrics(db: Session, today: date | None = None) -> dict:
    ctx = build_health_context(db, today)
    cases = db.query(UseCase).all()
    active = [c for c in cases if c.state == UseCaseState.Active.value]
    at_risk = 0
    for c in active:
        health, _ = suggest_health(c, ctx)
        if c.health in ("At risk", "Blocked") or health in ("At risk", "Blocked"):
            at_risk += 1
    durations = [days_in_stage(c, ctx.now) for c in active]
    return {
        "effort": effort_totals(db),
        "pipeline": pipeline_counts(db),
        "use_case_count": len(cases),
        "active": len(active),
        "at_risk": at_risk,
        "open_dependencies": db.query(Dependency).filter(Dependency.status != "Closed").count(),
        "overdue_actions": sum(ctx.overdue_actions.values()),
        "avg_days_in_stage": round(sum(durations) / len(durations), 1) if durations else 0,
        "cases": {c.id: {"name": c.name, "stage": c.stage, "state": c.state, "health": c.health} for c in cases},
    }


def record_snapshot(db: Session, day: date | None = None, metrics: dict | None = None) -> Snapshot:
    day = day or date.today()
    snap = db.query(Snapshot).filter(Snapshot.day == day).first()
    data = metrics if metrics is not None else build_metrics(db, day)
    if snap:
        snap.metrics = data
        snap.taken_at = now_utc()
    else:
        snap = Snapshot(day=day, metrics=data)
        db.add(snap)
    db.commit()
    return snap


def kpi_trends(db: Session, today: date | None = None, days: int = 56) -> dict:
    today = today or date.today()
    snaps = (
        db.query(Snapshot).filter(Snapshot.day >= today - timedelta(days=days)).order_by(Snapshot.day).all()
    )
    series = [
        {
            "day": s.day.isoformat(),
            "active": s.metrics.get("active", 0),
            "at_risk": s.metrics.get("at_risk", 0),
            "balance": (s.metrics.get("effort") or {}).get("balance", 0),
            "open_dependencies": s.metrics.get("open_dependencies", 0),
            "overdue_actions": s.metrics.get("overdue_actions", 0),
        }
        for s in snaps
    ]
    deltas: dict[str, float] = {}
    if series:
        current = build_metrics(db, today)
        week_ago = today - timedelta(days=7)
        ref = next((s for s in reversed(series) if s["day"] <= week_ago.isoformat()), series[0])
        deltas = {
            "active": current["active"] - ref["active"],
            "at_risk": current["at_risk"] - ref["at_risk"],
            "balance": current["effort"]["balance"] - ref["balance"],
            "open_dependencies": current["open_dependencies"] - ref["open_dependencies"],
            "since": ref["day"],
        }
    return {"series": series, "deltas": deltas}


def upcoming(db: Session, today: date | None = None, horizon: int = 14) -> list[dict]:
    today = today or date.today()
    end = today + timedelta(days=horizon)
    names = {c.id: c.name for c in db.query(UseCase).all()}
    out: list[dict] = []
    for c in db.query(UseCase).filter(UseCase.state == UseCaseState.Active.value, UseCase.target_date.is_not(None)):
        if c.target_date <= end:
            out.append({"kind": "target", "date": c.target_date.isoformat(), "title": f"{c.name}: {c.date_type.lower()} delivery date", "use_case_id": c.id, "overdue": c.target_date < today})
    for a in db.query(ActionItem).filter(ActionItem.due.is_not(None), ActionItem.state.notin_(["Done", "Not applicable"])):
        if a.due <= end:
            out.append({"kind": "action", "date": a.due.isoformat(), "title": f"{a.name} ({names.get(a.use_case_id, '')})", "use_case_id": a.use_case_id, "overdue": a.due < today})
    for i in db.query(ChecklistItem).filter(ChecklistItem.due.is_not(None), ChecklistItem.status == "Open"):
        if i.due <= end:
            out.append({"kind": "step", "date": i.due.isoformat(), "title": f"{i.title} ({names.get(i.use_case_id, '')})", "use_case_id": i.use_case_id, "overdue": i.due < today})
    out.sort(key=lambda r: r["date"])
    return out[:30]


def latest_steerco(db: Session) -> Report | None:
    return db.query(Report).filter(Report.status == "SteerCo").order_by(Report.end.desc()).first()


def _baseline_snapshot(db: Session, baseline: Report) -> Snapshot | None:
    snap = db.query(Snapshot).filter(Snapshot.day <= baseline.end).order_by(Snapshot.day.desc()).first()
    return snap or db.query(Snapshot).filter(Snapshot.day > baseline.end).order_by(Snapshot.day).first()


def steerco_delta(db: Session) -> dict:
    baseline = latest_steerco(db)
    if not baseline:
        return {"baseline": None, "moves": [], "health_changes": [], "new_cases": [], "audit": []}
    snap = _baseline_snapshot(db, baseline)
    past = (snap.metrics.get("cases") if snap else None) or {}
    moves, health_changes, new_cases = [], [], []
    for c in db.query(UseCase).all():
        before = past.get(c.id)
        if before is None:
            if snap:
                new_cases.append({"id": c.id, "name": c.name, "stage": c.stage})
            continue
        if before.get("stage") != c.stage or before.get("state") != c.state:
            moves.append({"id": c.id, "name": c.name, "from": before.get("stage"), "to": c.stage, "state_from": before.get("state"), "state_to": c.state})
        if before.get("health") != c.health:
            health_changes.append({"id": c.id, "name": c.name, "from": before.get("health"), "to": c.health})
    cutoff = datetime.combine(baseline.end, time.max, tzinfo=timezone.utc)
    logs = db.query(AuditLog).filter(AuditLog.at > cutoff).order_by(AuditLog.at.desc()).limit(60).all()
    return {
        "baseline": {"id": baseline.id, "name": baseline.name, "end": baseline.end.isoformat(), "snapshot_day": snap.day.isoformat() if snap else None},
        "moves": moves,
        "health_changes": health_changes,
        "new_cases": new_cases,
        "audit": [{"id": l.id, "at": l.at.isoformat(), "who": l.who, "what": l.what, "use_case_ids": l.use_case_ids} for l in logs],
    }


def today_kpis(db: Session, today: date | None = None) -> dict:
    m = build_metrics(db, today)
    return {
        "effort": m["effort"],
        "pipeline": m["pipeline"],
        "active": m["active"],
        "at_risk": m["at_risk"],
        "open_dependencies": m["open_dependencies"],
        "overdue_actions": m["overdue_actions"],
        "avg_days_in_stage": m["avg_days_in_stage"],
    }


def brief_facts(db: Session, today: date | None = None) -> list[dict]:
    """Source-tagged facts the brief may cite. Each has an id usable as a citation."""
    ctx = build_health_context(db, today)
    facts: list[dict] = []
    risky = []
    for c in db.query(UseCase).filter(UseCase.state == UseCaseState.Active.value):
        health, reasons = suggest_health(c, ctx)
        if health != "On track" or c.health != "On track":
            risky.append((0 if health == "Blocked" or c.health == "Blocked" else 1, c, reasons))
    risky.sort(key=lambda r: r[0])
    for _, c, reasons in risky[:3]:
        facts.append({"source": f"use_cases/{c.id}", "text": f"{c.name} ({c.stage}) is {c.health.lower()}" + (": " + "; ".join(reasons[:2]) if reasons else ""), "kind": "risk"})
    for d in db.query(Dependency).filter(Dependency.status != "Closed").order_by(Dependency.opened_at).limit(3):
        facts.append({"source": f"dependencies/{d.id}", "text": f"Open dependency: {d.name}" + (f" - {d.next_action}" if d.next_action else ""), "kind": "dependency"})
    e = effort_totals(db)
    facts.append({"source": "effort", "text": f"{e['balance']:.0f} of {e['budget']:.0f} person-days remain; {e['planned']:.0f} planned.", "kind": "effort"})
    for u in upcoming(db, today, 7)[:3]:
        facts.append({"source": f"use_cases/{u['use_case_id']}", "text": f"Due {u['date']}: {u['title']}", "kind": "upcoming"})
    return facts


def local_executive_brief(db: Session, today: date | None = None) -> dict:
    kpis = today_kpis(db, today)
    facts = brief_facts(db, today)
    lines = [{"text": f"{kpis['active']} active use cases; {kpis['at_risk']} at risk or blocked.", "source": "use_cases"}]
    by_kind = {}
    for f in facts:
        by_kind.setdefault(f["kind"], f)
    for kind in ("risk", "dependency", "effort"):
        if kind in by_kind and len(lines) < 3:
            lines.append({"text": by_kind[kind]["text"], "source": by_kind[kind]["source"]})
    for f in facts:
        if len(lines) >= 3:
            break
        if all(l["source"] != f["source"] or l["text"] != f["text"] for l in lines):
            lines.append({"text": f["text"], "source": f["source"]})
    return {"headline": "Delivery at a glance", "lines": lines[:3], "mode": "Workspace records"}


def resource_names(db: Session) -> dict[str, str]:
    return {r.id: r.name for r in db.query(Resource).all()}
