"""Grounding context, change-set construction and review proposals for the Copilot features."""

import re
from datetime import date
from difflib import SequenceMatcher
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from app.ai.tasks import ActOut, NotesOut
from app.models import ActionItem, ChecklistItem, Dependency, Resource, UseCase, UseCaseState, new_id
from app.services.lifecycle import stage_names
from app.services.metrics import effort_totals
from app.services.records import CHECKLIST_STATUSES
from app.services.rule_review import rule_review
from app.services.views import iso
from app.monitor import service as live_monitor

MAX_CONTEXT_CASES = 250
NOTE_FIELDS = {"next_milestone", "health", "target_date", "sponsor", "priority"}


def context_snapshot(db: Session, question: str = "") -> dict:
    people = {r.id: r.name for r in db.query(Resource).all()}
    cases = db.query(UseCase).all()
    if len(cases) > MAX_CONTEXT_CASES:
        terms = set(re.findall(r"[a-z0-9]{3,}", question.lower()))
        cases.sort(key=lambda c: -sum(1 for t in terms if t in c.name.lower()))
        cases = cases[:MAX_CONTEXT_CASES]
    names = {c.id: c.name for c in cases}
    open_actions = db.query(ActionItem).filter(ActionItem.state.notin_(["Done", "Not applicable"])).limit(200).all()
    return {
        "today": date.today().isoformat(),
        "stages": stage_names(db),
        "people": [{"id": pid, "name": name} for pid, name in people.items()],
        "use_cases": [
            {
                "id": c.id,
                "name": c.name,
                "stage": c.stage,
                "state": c.state,
                "priority": c.priority,
                "health": c.health,
                "owner": people.get(c.owner_id or "", None),
                "owner_id": c.owner_id,
                "sponsor": c.sponsor,
                "target_date": iso(c.target_date),
                "next_milestone": c.next_milestone[:200],
                "summary": c.summary[:240],
            }
            for c in cases
        ],
        "dependencies": [
            {"id": d.id, "name": d.name, "status": d.status, "owner": people.get(d.owner_id or "", None), "use_case_ids": d.use_case_ids, "next_action": d.next_action[:200]}
            for d in db.query(Dependency).filter(Dependency.status != "Closed").limit(100)
        ],
        "open_actions": [
            {"id": a.id, "use_case_id": a.use_case_id, "name": a.name[:160], "state": a.state, "owner": people.get(a.owner_id or "", None), "due": iso(a.due)}
            for a in open_actions
            if a.use_case_id in names
        ],
        "effort": effort_totals(db),
        # Optional live monitoring add-on: adds "live_pipelines" only while it is switched on.
        **live_monitor.context_for_copilot([{"id": c.id, "name": c.name, "stage": c.stage, "state": c.state} for c in cases]),
    }


def _value(obj: Any, field: str) -> Any:
    if field.startswith("cf."):
        return (getattr(obj, "custom_fields", None) or {}).get(field[3:])
    return jsonable_encoder(getattr(obj, field, None))


def _before(obj: Any, fields: dict) -> dict:
    return {name: _value(obj, name) for name in fields}


def build_ops(db: Session, act: ActOut) -> tuple[list[dict], list[str]]:
    """Turn the model's proposal into typed ops with server-read before-values. Returns (ops, dropped_reasons)."""
    ops: list[dict] = []
    notes: list[str] = []
    for op in act.ops:
        if op.op == "update_use_case":
            uc = db.get(UseCase, op.id or "")
            if not uc:
                notes.append(f"Unknown use case {op.id}")
                continue
            ops.append({"op": op.op, "id": uc.id, "fields": op.fields, "before": _before(uc, op.fields), "expected_version": uc.version})
        elif op.op in ("set_stage", "set_state"):
            if not db.get(UseCase, op.id or ""):
                notes.append(f"Unknown use case {op.id}")
                continue
            key = "stage" if op.op == "set_stage" else "state"
            ops.append({"op": op.op, "id": op.id, key: getattr(op, key) or "", "reason": op.reason or "Requested through Copilot"})
        elif op.op == "create_use_case":
            ops.append({"op": op.op, "fields": op.fields, "stage": op.stage or "Intake"})
        elif op.op == "create_dependency":
            ops.append({"op": op.op, "fields": op.fields})
        elif op.op == "create_action":
            if not db.get(UseCase, op.use_case_id or ""):
                notes.append(f"Unknown use case {op.use_case_id}")
                continue
            ops.append({"op": op.op, "use_case_id": op.use_case_id, "fields": op.fields})
        elif op.op in ("update_dependency", "update_action", "update_checklist_item"):
            model = {"update_dependency": Dependency, "update_action": ActionItem, "update_checklist_item": ChecklistItem}[op.op]
            obj = db.get(model, op.id or "")
            if not obj:
                notes.append(f"Unknown record {op.id}")
                continue
            ops.append({"op": op.op, "id": obj.id, "fields": op.fields, "before": _before(obj, op.fields)})
    return ops, notes


def _find_item(db: Session, case_id: str, title: str | None) -> ChecklistItem | None:
    if not title:
        return None
    items = db.query(ChecklistItem).filter(ChecklistItem.use_case_id == case_id).all()
    t = title.strip().lower()
    for item in items:
        if item.title.lower() == t:
            return item
    for item in items:
        if t in item.title.lower() or item.title.lower() in t:
            return item
    return None


def proposals_from_items(db: Session, raw_items: list[dict]) -> list[dict]:
    """Convert extracted items (AI or local rules) into reviewable proposals carrying a typed op."""
    cases = {c.id: c for c in db.query(UseCase).all()}
    proposals: list[dict] = []
    for item in raw_items:
        uc = cases.get(item.get("use_case_id") or "")
        base = {
            "id": new_id(),
            "use_case_id": uc.id if uc else None,
            "use_case_name": uc.name if uc else "",
            "kind": item.get("kind", "note"),
            "quote": item.get("quote", ""),
            "time": item.get("time", ""),
            "after": item.get("after", ""),
            "title": "",
            "field": "",
            "before": "",
            "op": None,
            "decision": "Pending",
        }
        if not uc:
            base.update(title="Which use case?", decision="Clarify")
            proposals.append(base)
            continue
        kind = item.get("kind", "note")
        after = str(item.get("after", "")).strip()
        if kind == "checklist":
            ci = _find_item(db, uc.id, item.get("checklist_title"))
            if ci is None:
                kind = "note"
            else:
                base["title"] = ci.title
                if after in CHECKLIST_STATUSES:
                    base.update(field="status", before=ci.status)
                    base["op"] = {"op": "update_checklist_item", "id": ci.id, "fields": {"status": after}, "before": {"status": ci.status}}
                else:
                    new_notes = (ci.notes + "\n" if ci.notes else "") + after
                    base.update(field="notes", before=ci.notes, after=new_notes)
                    base["op"] = {"op": "update_checklist_item", "id": ci.id, "fields": {"notes": new_notes}, "before": {"notes": ci.notes}}
        if kind == "action":
            base.update(title="New action", field="name", after=after)
            base["op"] = {"op": "create_action", "use_case_id": uc.id, "fields": {"name": after[:400]}}
        elif kind == "field":
            field = item.get("field") or ""
            if field in NOTE_FIELDS:
                base.update(title=field.replace("_", " "), field=field, before=_value(uc, field) or "")
                base["op"] = {"op": "update_use_case", "id": uc.id, "fields": {field: after}, "before": {field: _value(uc, field)}, "expected_version": uc.version}
            else:
                kind = "note"
        if kind == "note" and base["op"] is None:
            base.update(title="Progress note", field="note")
            base["op"] = {"op": "log_note", "use_case_id": uc.id, "text": after}
        if item.get("clarify"):
            base["decision"] = "Clarify"
        base["kind"] = kind
        proposals.append(base)
    return proposals


def local_proposals(db: Session, text: str) -> list[dict]:
    cases = [{"id": c.id, "name": c.name} for c in db.query(UseCase).filter(UseCase.state != UseCaseState.Rejected.value)]
    return proposals_from_items(db, rule_review(cases, text))


def ai_proposals(db: Session, out: NotesOut) -> list[dict]:
    return proposals_from_items(db, [i.model_dump() for i in out.items])


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{3,}", text.lower())}


def duplicate_candidates(db: Session, name: str, summary: str, threshold: float = 0.5) -> list[dict]:
    draft_tokens = _tokens(name + " " + summary)
    out = []
    for c in db.query(UseCase).all():
        name_ratio = SequenceMatcher(None, name.lower(), c.name.lower()).ratio()
        other = _tokens(c.name + " " + c.summary)
        jaccard = len(draft_tokens & other) / len(draft_tokens | other) if draft_tokens and other else 0
        score = max(name_ratio if name_ratio >= 0.8 else 0, jaccard * 1.4)
        if score >= threshold:
            out.append({"id": c.id, "name": c.name, "stage": c.stage, "score": round(min(score, 1.0), 2)})
    out.sort(key=lambda r: -r["score"])
    return out[:5]
