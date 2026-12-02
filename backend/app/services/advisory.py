import json
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.ai.inference import InferenceError, complete, connection_info
from app.models import AdvisoryCache, Dependency, EffortEntry, Resource, UseCase, WorkspaceMeta
from app.services.replan import simulate

BRIEFS = {
    "analysis": "Analyse delivery readiness, risk, open decisions and next actions. Return JSON array with title, evidence, action, caseIds.",
    "optimize": "Optimize delivery sequence and resource plan. Return JSON array; optional entryId and proposedWeek for feasible moves.",
    "products": "Recommend reusable data products with at least two caseIds. Include grain, sources, contract.",
}


def _snapshot(db: Session, kind: str) -> dict:
    cases = db.query(UseCase).all()
    deps = db.query(Dependency).filter(Dependency.status != "Closed").all()
    ws = db.query(WorkspaceMeta).first()
    today = datetime.now(timezone.utc).date().isoformat()
    case_rows = [
        {
            "id": c.id,
            "name": c.name,
            "stage": c.stage,
            "priority": c.priority,
            "health": c.health,
            "next": c.next_milestone[:320],
            "summary": c.summary[:320],
        }
        for c in cases
    ]
    snap = {
        "today": today,
        "cases": case_rows,
        "dependencies": [{"name": d.name, "cases": d.use_case_ids, "next": d.next_action[:320]} for d in deps],
    }
    if kind != "products":
        entries = db.query(EffortEntry).all()
        used = sum(e.days for e in entries if e.kind == "Actual")
        planned = sum(e.days for e in entries if e.kind == "Planned")
        budget = ws.budget_person_days if ws else 260
        resources = db.query(Resource).all()
        snap["effort"] = {"budget": budget, "used": used, "planned": planned, "balance": budget - used}
        snap["resources"] = [{"id": r.id, "name": r.name, "capacity": r.capacity_per_week}]
        snap["allocations"] = [
            {"id": e.id, "caseId": e.use_case_id, "resource": e.resource_id, "week": e.week.isoformat(), "days": e.days}
            for e in entries
            if e.kind == "Planned" and e.use_case_id
        ]
    return snap


async def run_advisory(db: Session, kind: str) -> dict:
    if kind not in BRIEFS:
        raise InferenceError("Unknown analysis type.", 400)
    snap = _snapshot(db, kind)
    if not snap["cases"]:
        raise InferenceError("Add a use case first.", 400)
    info = connection_info()
    if not info["configured"]:
        raise InferenceError("Configure CAII_BASE_URL and CAII_MODEL.", 400)
    raw = await complete(
        [
            {"role": "system", "content": BRIEFS[kind] + " Output only a JSON array."},
            {"role": "user", "content": json.dumps(snap)},
        ]
    )
    text = raw.strip().replace("```json", "").replace("```", "")
    data = json.loads(text)
    if not isinstance(data, list):
        data = data.get("items", [])
    valid_ids = {c.id for c in db.query(UseCase).all()}
    rows = []
    for item in data[:24]:
        if not item or not isinstance(item.get("caseIds"), list):
            continue
        case_ids = list({x for x in item["caseIds"] if x in valid_ids})
        need = 2 if kind == "products" else 1
        if len(case_ids) < need:
            continue
        row = {
            "id": str(uuid.uuid4()),
            "title": str(item.get("title", ""))[:160],
            "evidence": str(item.get("evidence", ""))[:1400],
            "action": str(item.get("action", ""))[:1000],
            "caseIds": case_ids,
        }
        if kind == "products":
            row["grain"] = str(item.get("grain", "To confirm"))[:700]
            row["sources"] = str(item.get("sources", "To confirm"))[:700]
            row["contract"] = str(item.get("contract", "To confirm"))[:700]
        if kind == "optimize" and item.get("entryId") and item.get("proposedWeek"):
            try:
                entries = [
                    {
                        "id": e.id,
                        "caseId": e.use_case_id,
                        "resource": e.resource_id,
                        "week": e.week.isoformat(),
                        "days": e.days,
                        "kind": e.kind,
                    }
                    for e in db.query(EffortEntry).all()
                ]
                cases = [{"id": c.id, "priority": c.priority, "rank": c.rank} for c in db.query(UseCase).all()]
                resources = [{"id": r.id, "name": r.name, "capacity": r.capacity_per_week} for r in db.query(Resource).all()]
                plan = simulate(entries, cases, resources, item["entryId"], item["proposedWeek"])
                row["plan"] = {"entryId": item["entryId"], "week": item["proposedWeek"], **plan}
            except ValueError:
                pass
        rows.append(row)
        if len(rows) >= 12:
            break
    ws = db.query(WorkspaceMeta).first()
    result = {
        "rows": rows,
        "kind": kind,
        "model": get_settings_model(),
        "at": datetime.now(timezone.utc).isoformat(),
        "sourceVersion": ws.version if ws else 0,
    }
    cache = db.query(AdvisoryCache).filter(AdvisoryCache.kind == kind).first()
    if not cache:
        cache = AdvisoryCache(kind=kind)
        db.add(cache)
    cache.rows = rows
    cache.model = result["model"]
    cache.at = datetime.now(timezone.utc)
    cache.source_version = result["sourceVersion"]
    db.commit()
    return result


def get_settings_model() -> str:
    from app.config import get_settings

    return get_settings().caii_model or "unconfigured"