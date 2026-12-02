"""Insights: delivery analysis, optimization and reusable data products."""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from app.ai import tasks
from app.ai.inference import InferenceError, connection_info
from app.models import AdvisoryCache, Dependency, EffortEntry, Resource, UseCase, UseCaseState, WorkspaceMeta
from app.services import replan
from app.services.metrics import effort_totals
from app.services.views import iso

KINDS = tuple(tasks.ADVISORY_BRIEFS)


def _clip(value: str | None, n: int = 320) -> str:
    return (value or "").strip()[:n]


def snapshot(db: Session, kind: str) -> dict:
    people = {r.id: r.name for r in db.query(Resource).all()}
    cases = []
    for c in db.query(UseCase).filter(UseCase.state != UseCaseState.Rejected.value):
        done = sum(1 for i in c.checklist_items if i.status in ("Done", "N/A"))
        cases.append(
            {
                "id": c.id,
                "name": c.name,
                "outcome": _clip(c.summary),
                "scope": _clip(c.agreed or c.requested),
                "stage": c.stage,
                "state": c.state,
                "priority": c.priority,
                "rank": c.rank,
                "health": c.health,
                "next": _clip(c.next_milestone),
                "owner": people.get(c.owner_id or ""),
                "target": iso(c.target_date),
                "steps_done": done,
                "steps_total": len(c.checklist_items),
                "architecture": [[_clip(n.get("name"), 90), n.get("group"), n.get("status")] for n in (c.architecture or {}).get("nodes", [])],
            }
        )
    snap: dict = {
        "today": date.today().isoformat(),
        "cases": cases,
        "dependencies": [
            {"name": d.name, "cases": d.use_case_ids, "next": _clip(d.next_action), "owner": people.get(d.owner_id or "")}
            for d in db.query(Dependency).filter(Dependency.status != "Closed")
        ],
    }
    if kind != "products":
        snap["effort"] = {"unit": "person-days", **effort_totals(db)}
        snap["resources"] = [{"id": r.id, "name": r.name, "capacity_days_per_week": r.capacity_per_week} for r in db.query(Resource)]
        snap["allocations"] = [
            {"id": e.id, "case_id": e.use_case_id, "resource": e.resource_id, "week": e.week.isoformat(), "days": e.days}
            for e in db.query(EffortEntry).filter(EffortEntry.kind == "Planned", EffortEntry.use_case_id.is_not(None))
        ]
    return snap


async def run_advisory(db: Session, kind: str) -> dict:
    if kind not in KINDS:
        raise InferenceError("Unknown analysis type.", 400)
    snap = snapshot(db, kind)
    if not snap["cases"]:
        raise InferenceError("Add a use case first.", 400)
    if not connection_info()["configured"]:
        raise InferenceError("Set CAII_BASE_URL and CAII_MODEL to enable AI insights.", 400)
    valid_ids = {c["id"] for c in snap["cases"]}
    out = await tasks.advisory(kind, snap, valid_ids)
    today = date.today().isoformat()
    rows: list[dict] = []
    for item in out.items:
        case_ids = list(dict.fromkeys(i for i in item.case_ids if i in valid_ids))
        if len(case_ids) < (2 if kind == "products" else 1) or not item.title.strip() or not item.action.strip():
            continue
        row = {
            "id": str(uuid.uuid4()),
            "title": _clip(item.title, 160),
            "evidence": _clip(item.evidence, 1400),
            "action": _clip(item.action, 1000),
            "caseIds": case_ids,
        }
        if kind == "products":
            row["grain"] = _clip(item.grain, 700) or "To confirm"
            row["sources"] = _clip(item.sources, 700) or "To confirm"
            row["contract"] = _clip(item.contract, 700) or "To confirm"
        if kind == "optimize" and item.entry_id and item.proposed_week and item.proposed_week >= today:
            try:
                plan = replan.plan_for(db, item.entry_id, item.proposed_week)
                if plan["moves"][0]["to"] >= today:
                    row["plan"] = {"entryId": item.entry_id, "week": item.proposed_week, **plan}
            except (ValueError, StopIteration):
                pass
        rows.append(row)
        if len(rows) >= 12:
            break
    if out.items and not rows:
        raise InferenceError("The model returned no recommendations linked to valid use cases. Run it again.", 502)
    ws = db.query(WorkspaceMeta).first()
    cache = db.get(AdvisoryCache, kind) or AdvisoryCache(kind=kind)
    cache.rows = rows
    cache.model = connection_info()["model"]
    cache.at = datetime.now(timezone.utc)
    cache.source_version = ws.version if ws else 0
    db.add(cache)
    db.commit()
    return {"kind": kind, "rows": rows, "model": cache.model, "at": cache.at.isoformat()}


def cached(db: Session, kind: str) -> dict:
    cache = db.get(AdvisoryCache, kind)
    if not cache:
        return {"kind": kind, "rows": [], "model": "", "at": None}
    return {"kind": kind, "rows": cache.rows, "model": cache.model, "at": cache.at.isoformat() if cache.at else None}
