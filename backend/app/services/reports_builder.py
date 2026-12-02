"""Weekly status and SteerCo pack: facts are computed here; a model may only word them and cite sources."""

import re
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.orm import Session

from app.models import AuditLog, Dependency, Report, Resource, UseCase, UseCaseState, WorkspaceMeta, new_id
from app.services.alerts import compute_alerts
from app.services.lifecycle import build_health_context, suggest_health
from app.services.metrics import effort_totals, kpi_trends, latest_steerco, pipeline_counts, steerco_delta, today_kpis, upcoming

TEMPLATES = Path(__file__).resolve().parents[1] / "reports" / "templates"
_env = Environment(loader=FileSystemLoader(str(TEMPLATES)), autoescape=select_autoescape(["html"]))
CITATION = re.compile(r"\s*\{([a-z_]+(?:/[\w-]+)?)\}")
STAGE_EVENTS = ("Advanced", "Skipped ahead", "Moved back", "Paused", "Resumed", "Rejected", "Created use case")


def _window(start: date, end: date) -> tuple[datetime, datetime]:
    return datetime.combine(start, time.min, tzinfo=timezone.utc), datetime.combine(end, time.max, tzinfo=timezone.utc)


def collect_facts(db: Session, start: date, end: date, kind: str = "weekly") -> list[dict]:
    """Every fact has a section, text and a citable source (record path)."""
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


def create_report(db: Session, start: date, end: date, kind: str, structure: dict, name: str | None = None) -> Report:
    body = structure_to_body(structure)
    label = "SteerCo pack" if kind == "steerco" else "Weekly status"
    report = Report(id=new_id(), name=name or f"{label} {start.isoformat()} to {end.isoformat()}", start=start, end=end, status="Draft", kind=kind, body=body, refs=references(body), data={"headline": structure["headline"]})
    db.add(report)
    db.commit()
    return report


def draft_report(db: Session, start: date, end: date, kind: str = "weekly", structure: dict | None = None) -> Report:
    if structure is None:
        facts = collect_facts(db, start, end, kind)
        headline = "SteerCo pack" if kind == "steerco" else "Weekly status"
        structure = local_structure(facts, f"{headline}: {start.isoformat()} to {end.isoformat()}")
    return create_report(db, start, end, kind, structure)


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
