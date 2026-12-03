"""Weekly status and SteerCo pack: facts are computed here; a model may only word them and cite sources."""

import re
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.orm import Session

from app.models import ActionItem, AuditLog, ChecklistItem, Dependency, EffortEntry, Report, Resource, UseCase, UseCaseState, WorkspaceMeta, new_id
from app.services.alerts import compute_alerts
from app.services.lifecycle import build_health_context, suggest_health
from app.services import brand_style
from app.services.metrics import effort_totals, kpi_trends, latest_steerco, pipeline_counts, steerco_delta, today_kpis, upcoming

TEMPLATES = Path(__file__).resolve().parents[1] / "reports" / "templates"
_env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=select_autoescape(["html"]))
CITATION = re.compile(r"\s*\{([a-z_]+(?:/[\w-]+)?)\}")
STAGE_EVENTS = ("Advanced", "Skipped ahead", "Moved back", "Paused", "Resumed", "Rejected", "Created use case")


def _window(start: date, end: date) -> tuple[datetime, datetime]:
    return datetime.combine(start, time.min, tzinfo=timezone.utc), datetime.combine(end, time.max, tzinfo=timezone.utc)


def case_detail(db: Session, uc: UseCase, start: date, end: date, ctx=None, people: dict[str, str] | None = None) -> dict:
    """Everything a status report says about one use case, as structured data."""
    lo, hi = _window(start, end)
    ctx = ctx or build_health_context(db, end)
    people = people if people is not None else {r.id: r.name for r in db.query(Resource).all()}
    health, reasons = suggest_health(uc, ctx)
    items = db.query(ChecklistItem).filter(ChecklistItem.use_case_id == uc.id).all()
    current = [i for i in items if i.stage == uc.stage]
    highlights = [
        e.what + (f" ({e.reason})" if e.reason else "")
        for e in db.query(AuditLog).filter(AuditLog.at >= lo, AuditLog.at <= hi).order_by(AuditLog.at)
        if uc.id in (e.use_case_ids or []) and e.what.startswith(STAGE_EVENTS)
    ]
    actions = db.query(ActionItem).filter(ActionItem.use_case_id == uc.id).order_by(ActionItem.due.is_(None), ActionItem.due).all()
    open_actions = [
        {"name": a.name, "state": a.state, "owner": people.get(a.owner_id or "", ""), "due": a.due.isoformat() if a.due else "", "overdue": bool(a.due and a.due < end)}
        for a in actions
        if a.state not in ("Done", "Not applicable")
    ]
    deps = [
        {"id": d.id, "name": d.name, "status": d.status, "owner": people.get(d.owner_id or "", ""), "next_action": d.next_action}
        for d in db.query(Dependency).filter(Dependency.status != "Closed").order_by(Dependency.opened_at)
        if uc.id in (d.use_case_ids or [])
    ]
    effort = db.query(EffortEntry).filter(EffortEntry.use_case_id == uc.id, EffortEntry.opening.is_(False)).all()
    return {
        "id": uc.id,
        "name": uc.name,
        "summary": uc.summary,
        "stage": uc.stage,
        "state": uc.state,
        "health": uc.health,
        "suggested_health": health,
        "health_reasons": reasons,
        "priority": uc.priority,
        "owner": people.get(uc.owner_id or "", ""),
        "sponsor": uc.sponsor,
        "target_date": uc.target_date.isoformat() if uc.target_date else "",
        "date_type": uc.date_type,
        "next_milestone": uc.next_milestone,
        "progress_done": sum(1 for i in items if i.status in ("Done", "N/A")),
        "progress_total": len(items),
        "stage_open_steps": [i.title for i in current if i.status == "Open"],
        "highlights": highlights,
        "open_actions": open_actions,
        "completed_actions": sum(1 for a in actions if a.state == "Done"),
        "dependencies": deps,
        "effort_actual": round(sum(e.days for e in effort if e.kind == "Actual"), 1),
        "effort_planned": round(sum(e.days for e in effort if e.kind == "Planned"), 1),
        "effort_actual_in_period": round(sum(e.days for e in effort if e.kind == "Actual" and start <= e.week <= end), 1),
    }


def portfolio_details(db: Session, start: date, end: date) -> list[dict]:
    ctx = build_health_context(db, end)
    people = {r.id: r.name for r in db.query(Resource).all()}
    cases = db.query(UseCase).filter(UseCase.state != UseCaseState.Rejected.value).order_by(UseCase.rank.is_(None), UseCase.rank, UseCase.name).all()
    return [case_detail(db, c, start, end, ctx, people) for c in cases]


def case_facts(db: Session, uc: UseCase, start: date, end: date) -> list[dict]:
    d = case_detail(db, uc, start, end)
    src = f"use_cases/{uc.id}"
    facts: list[dict] = []
    status = f"{d['name']} is in {d['stage']} and {d['health'].lower()}"
    if d["state"] != "Active":
        status += f" ({d['state'].lower()})"
    if d["owner"]:
        status += f", led by {d['owner']}"
    if d["target_date"]:
        status += f", {d['date_type'].lower()} {d['target_date']}"
    facts.append({"section": "Status", "source": src, "text": status + "."})
    if d["next_milestone"]:
        facts.append({"section": "Status", "source": src, "text": f"Next milestone: {d['next_milestone'].rstrip('.')}."})
    if d["progress_total"]:
        facts.append({"section": "Progress", "source": src, "text": f"{d['progress_done']} of {d['progress_total']} checklist steps are complete."})
    for step in d["stage_open_steps"][:5]:
        facts.append({"section": "Progress", "source": src, "text": f"Open step in {d['stage']}: {step}."})
    for h in d["highlights"]:
        facts.append({"section": "Highlights", "source": src, "text": h.rstrip(".") + "."})
    for a in d["open_actions"][:8]:
        who = f", {a['owner']}" if a["owner"] else ""
        due = f", due {a['due']}" if a["due"] else ""
        late = " (overdue)" if a["overdue"] else ""
        facts.append({"section": "Actions", "source": src, "text": f"{a['name']} ({a['state'].lower()}{who}{due}){late}."})
    if d["suggested_health"] != d["health"] and d["health_reasons"]:
        facts.append({"section": "Risks and dependencies", "source": src, "text": f"Health looks {d['suggested_health'].lower()}: {'; '.join(d['health_reasons'][:3])}."})
    for dep in d["dependencies"]:
        who = dep["owner"] or "no owner"
        facts.append({"section": "Risks and dependencies", "source": f"dependencies/{dep['id']}", "text": f"{dep['name']} ({dep['status'].lower()}, {who})" + (f": {dep['next_action']}" if dep["next_action"] else "") + "."})
    facts.append(
        {"section": "Resources", "source": "effort", "text": f"{d['effort_actual']:g} person-days used in total ({d['effort_actual_in_period']:g} in this period), {d['effort_planned']:g} planned."}
    )
    return facts


def collect_facts(db: Session, start: date, end: date, kind: str = "weekly", use_case_id: str | None = None) -> list[dict]:
    """Every fact has a section, text and a citable source (record path)."""
    if use_case_id:
        uc = db.get(UseCase, use_case_id)
        if not uc:
            raise ValueError("Use case not found")
        return case_facts(db, uc, start, end)
    facts: list[dict] = []
    lo, hi = _window(start, end)
    ctx = build_health_context(db, end)
    people = {r.id: r.name for r in db.query(Resource).all()}
    cases = db.query(UseCase).order_by(UseCase.rank.is_(None), UseCase.rank, UseCase.name).all()

    if kind == "steerco":
        delta = steerco_delta(db)
        if delta["baseline"]:
            for m in delta["moves"]:
                facts.append({"section": "Changes since the last SteerCo", "source": f"use_cases/{m['id']}", "text": f"{m['name']} moved from {m['from']} to {m['to']}."})
            for h in delta["health_changes"]:
                facts.append({"section": "Changes since the last SteerCo", "source": f"use_cases/{h['id']}", "text": f"{h['name']} health changed from {h['from']} to {h['to']}."})
            for n in delta["new_cases"]:
                facts.append({"section": "Changes since the last SteerCo", "source": f"use_cases/{n['id']}", "text": f"New use case: {n['name']} ({n['stage']})."})
        else:
            facts.append({"section": "Changes since the last SteerCo", "source": "reports", "text": "No SteerCo baseline recorded yet. Mark a reviewed report as the SteerCo baseline to enable comparisons."})

    events = db.query(AuditLog).filter(AuditLog.at >= lo, AuditLog.at <= hi).order_by(AuditLog.at).all()
    for e in events:
        if e.what.startswith(STAGE_EVENTS) and e.use_case_ids:
            facts.append({"section": "Highlights", "source": f"use_cases/{e.use_case_ids[0]}", "text": e.what + (f" ({e.reason})" if e.reason else "") + "."})
    done_actions = [e for e in events if e.what.startswith("Updated action") and any(c.get("after") == "Done" for c in e.changes or [])]
    if done_actions:
        facts.append({"section": "Highlights", "source": "use_cases", "text": f"{len(done_actions)} action item(s) were completed."})

    for c in cases:
        if c.state != UseCaseState.Active.value:
            continue
        health, reasons = suggest_health(c, ctx)
        text = f"{c.name}: {c.stage}, {c.health.lower()}"
        if c.owner_id:
            text += f", led by {people.get(c.owner_id, '')}"
        if c.target_date:
            text += f", {c.date_type.lower()} {c.target_date.isoformat()}"
        if c.next_milestone:
            text += f". Next: {c.next_milestone.rstrip('.')}"
        facts.append({"section": "Use-case status", "source": f"use_cases/{c.id}", "text": text + "."})
        if health != "On track" and c.health == "On track":
            facts.append({"section": "Risks and dependencies", "source": f"use_cases/{c.id}", "text": f"{c.name} looks {health.lower()}: {'; '.join(reasons[:2])}."})

    for d in db.query(Dependency).filter(Dependency.status != "Closed").order_by(Dependency.opened_at):
        who = people.get(d.owner_id or "", "no owner")
        facts.append({"section": "Risks and dependencies", "source": f"dependencies/{d.id}", "text": f"{d.name} ({d.status.lower()}, {who})" + (f": {d.next_action}" if d.next_action else "")})

    for a in compute_alerts(db, end)[:8]:
        if a["severity"] == "high":
            src = f"use_cases/{a['use_case_id']}" if a.get("use_case_id") else (f"dependencies/{a['dependency_id']}" if a.get("dependency_id") else "use_cases")
            facts.append({"section": "Decisions needed", "source": src, "text": a["title"] + "."})

    e = effort_totals(db)
    facts.append({"section": "Resources", "source": "effort", "text": f"{e['budget']:.0f} person-days approved, {e['used']:.0f} consumed, {e['balance']:.0f} remaining, {e['planned']:.0f} planned ({e['headroom']:.0f} unplanned)."})
    return facts


def local_structure(facts: list[dict], headline: str) -> dict:
    order: list[str] = []
    grouped: dict[str, list[dict]] = {}
    for f in facts:
        if f["section"] not in grouped:
            order.append(f["section"])
            grouped[f["section"]] = []
        grouped[f["section"]].append({"text": f["text"], "source": f["source"]})
    return {"headline": headline, "sections": [{"title": s, "lines": grouped[s]} for s in order]}


def structure_to_body(structure: dict) -> str:
    lines = [f"# {structure['headline']}"]
    for section in structure["sections"]:
        lines += ["", f"## {section['title']}"]
        for line in section["lines"]:
            lines.append(f"- {line['text'].rstrip()} {{{line['source']}}}")
    return "\n".join(lines)


def parse_body(body: str) -> dict:
    """Parse the editable report text back into sections (citation markers removed)."""
    headline = ""
    sections: list[dict] = []
    for raw in body.splitlines():
        line = raw.rstrip()
        if line.startswith("# "):
            headline = line[2:].strip()
        elif line.startswith("## "):
            sections.append({"title": line[3:].strip(), "lines": []})
        elif line.strip():
            text = CITATION.sub("", line.lstrip("-• ").strip())
            if not sections:
                sections.append({"title": "Summary", "lines": []})
            sections[-1]["lines"].append({"text": text})
    return {"headline": headline, "sections": sections}


def references(body: str) -> list[str]:
    return list(dict.fromkeys(CITATION.findall(body)))


def create_report(db: Session, start: date, end: date, kind: str, structure: dict, name: str | None = None, use_case_id: str | None = None) -> Report:
    body = structure_to_body(structure)
    label = "SteerCo pack" if kind == "steerco" else "Weekly status"
    default_name = f"{label} {start.isoformat()} to {end.isoformat()}"
    if use_case_id:
        uc = db.get(UseCase, use_case_id)
        if uc:
            default_name = f"{label}: {uc.name}, {start.isoformat()} to {end.isoformat()}"
    report = Report(
        id=new_id(),
        name=(name or default_name)[:256],
        start=start,
        end=end,
        status="Draft",
        kind=kind,
        body=body,
        refs=references(body),
        data={"headline": structure["headline"]},
        scope="use_case" if use_case_id else "portfolio",
        use_case_id=use_case_id,
    )
    db.add(report)
    db.commit()
    return report


def draft_report(db: Session, start: date, end: date, kind: str = "weekly", structure: dict | None = None, use_case_id: str | None = None) -> Report:
    if structure is None:
        facts = collect_facts(db, start, end, kind, use_case_id)
        headline = "SteerCo pack" if kind == "steerco" else "Weekly status"
        structure = local_structure(facts, f"{headline}: {start.isoformat()} to {end.isoformat()}")
    return create_report(db, start, end, kind, structure, use_case_id=use_case_id)


def digest_context(db: Session) -> dict:
    ws = db.query(WorkspaceMeta).first()
    baseline = latest_steerco(db)
    delta = steerco_delta(db)
    alerts = compute_alerts(db)[:8]
    kpis = today_kpis(db)
    trends = kpi_trends(db)
    people = {r.id: r.name for r in db.query(Resource).all()}
    rows = []
    for c in db.query(UseCase).filter(UseCase.state == UseCaseState.Active.value).order_by(UseCase.rank.is_(None), UseCase.rank, UseCase.name):
        rows.append({"name": c.name, "stage": c.stage, "health": c.health, "priority": c.priority, "owner": people.get(c.owner_id or "", ""), "target": c.target_date.isoformat() if c.target_date else "", "next": c.next_milestone})
    return {
        "brand": {**brand_style.palette(), "label": brand_style.label()},
        "as_of": (ws.as_of if ws and ws.as_of else date.today()).isoformat(),
        "kpis": kpis,
        "deltas": trends["deltas"],
        "pipeline": pipeline_counts(db),
        "alerts": alerts,
        "rows": rows,
        "upcoming": upcoming(db, date.today(), 14)[:10],
        "baseline": baseline.name if baseline else None,
        "moves": delta["moves"],
        "health_changes": delta["health_changes"],
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }


def digest_html(db: Session) -> str:
    return _env.get_template("digest.html").render(**digest_context(db))
