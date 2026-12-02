import csv
import io
import re
from datetime import date, datetime
from typing import Any

from dateutil import parser as dateparser
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy.orm import Session

from app.models import ActionItem, CustomFieldDef, Dependency, EffortEntry, Resource, UseCase
from app.services.lifecycle import stage_names
from app.services.views import portfolio_rows

MAX_ROWS = 2000

BASE_FIELDS = {
    "id": "ID (match key)",
    "name": "Name",
    "stage": "Stage",
    "priority": "Priority",
    "health": "Health",
    "owner_id": "Delivery lead",
    "sponsor": "Sponsor",
    "target_date": "Target date",
    "next_milestone": "Next milestone",
    "summary": "Summary",
    "requested": "Business request",
    "offered": "Engineering offer",
    "agreed": "Agreed scope",
    "conditions": "Conditions",
    "rank": "Rank",
}

HEADER_SYNONYMS = {
    "id": "id",
    "use case id": "id",
    "name": "name",
    "use case": "name",
    "usecase": "name",
    "project": "name",
    "title": "name",
    "initiative": "name",
    "use case name": "name",
    "idea": "name",
    "due": "target_date",
    "deadline": "target_date",
    "end date": "target_date",
    "lifecycle stage": "stage",
    "ragstatus": "health",
    "rag status": "health",
    "p": "priority",
    "stage": "stage",
    "phase": "stage",
    "status": "stage",
    "delivery stage": "stage",
    "priority": "priority",
    "health": "health",
    "rag": "health",
    "sponsor": "sponsor",
    "business sponsor": "sponsor",
    "target": "target_date",
    "target date": "target_date",
    "due date": "target_date",
    "delivery date": "target_date",
    "go live": "target_date",
    "owner": "owner_id",
    "lead": "owner_id",
    "delivery lead": "owner_id",
    "accountable owner": "owner_id",
    "next": "next_milestone",
    "next step": "next_milestone",
    "next milestone": "next_milestone",
    "next action": "next_milestone",
    "summary": "summary",
    "description": "summary",
    "outcome": "summary",
    "business outcome": "summary",
    "requested": "requested",
    "request": "requested",
    "offered": "offered",
    "agreed": "agreed",
    "agreed scope": "agreed",
    "conditions": "conditions",
    "rank": "rank",
    "priority rank": "rank",
}

STAGE_WORDS = {
    "intake": "Intake", "new": "Intake", "idea": "Intake", "backlog": "Intake", "request": "Intake", "requested": "Intake",
    "qualify": "Qualify", "qualification": "Qualify", "triage": "Qualify", "assessment": "Qualify",
    "scope": "Scope", "scoping": "Scope", "negotiation": "Scope", "onboarding": "Scope", "agreed": "Scope",
    "discover": "Discover", "discovery": "Discover", "analysis": "Discover", "requirements": "Discover",
    "design": "Design", "architecture": "Design", "designing": "Design",
    "build": "Build", "develop": "Build", "development": "Build", "wip": "Build", "in progress": "Build", "implementation": "Build", "dev": "Build",
    "deploy": "Deploy", "deployment": "Deploy", "uat": "Deploy", "testing": "Deploy", "test": "Deploy", "release": "Deploy", "go-live": "Deploy",
    "live": "Live", "production": "Live", "prod": "Live", "done": "Live", "complete": "Live", "completed": "Live", "commissioned": "Live", "delivered": "Live",
}
STATE_WORDS = {
    "on hold": "On hold", "hold": "On hold", "paused": "On hold", "deferred": "On hold", "parked": "On hold",
    "rejected": "Rejected", "declined": "Rejected", "cancelled": "Rejected", "canceled": "Rejected", "dropped": "Rejected",
}
PRIORITY_WORDS = {
    "high": "High", "h": "High", "p1": "High", "1": "High", "critical": "High", "urgent": "High",
    "medium": "Medium", "med": "Medium", "m": "Medium", "p2": "Medium", "2": "Medium", "normal": "Medium",
    "low": "Low", "l": "Low", "p3": "Low", "3": "Low", "minor": "Low",
}
HEALTH_WORDS = {
    "on track": "On track", "green": "On track", "ok": "On track", "good": "On track", "g": "On track",
    "at risk": "At risk", "amber": "At risk", "yellow": "At risk", "risk": "At risk", "a": "At risk",
    "blocked": "Blocked", "red": "Blocked", "r": "Blocked", "off track": "Blocked",
}


def target_fields(db: Session) -> dict[str, str]:
    fields = dict(BASE_FIELDS)
    for cf in db.query(CustomFieldDef).all():
        fields[f"cf.{cf.key}"] = cf.label
    return fields


def deterministic_map(headers: list[str], db: Session | None = None) -> dict[str, str]:
    labels = {}
    if db is not None:
        labels = {cf.label.strip().lower(): f"cf.{cf.key}" for cf in db.query(CustomFieldDef).all()}
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for h in headers:
        key = re.sub(r"[_\-]+", " ", h.strip().lower())
        field = HEADER_SYNONYMS.get(key) or labels.get(key)
        if field and field not in used:
            mapping[h] = field
            used.add(field)
    return mapping


def parse_upload(filename: str, raw: bytes) -> tuple[list[str], list[dict[str, str]]]:
    if filename.lower().endswith(".csv"):
        text = raw.decode("utf-8-sig", errors="replace")
        reader = csv.DictReader(io.StringIO(text))
        headers = [h.strip() for h in (reader.fieldnames or []) if h and h.strip()]
        rows = [{h.strip(): (v or "").strip() for h, v in row.items() if h and h.strip()} for row in reader]
        return headers, rows[:MAX_ROWS]
    try:
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception:
        raise ValueError("Could not read the file. Upload an .xlsx or .csv file.")
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    headers = [str(c or "").strip() for c in next(rows_iter, [])]
    rows: list[dict[str, str]] = []
    for r in rows_iter:
        if not any(c not in (None, "") for c in r):
            continue
        row = {}
        for i, h in enumerate(headers):
            if not h or i >= len(r):
                continue
            v = r[i]
            if isinstance(v, datetime):
                v = v.date().isoformat()
            elif isinstance(v, date):
                v = v.isoformat()
            row[h] = "" if v is None else str(v).strip()
        rows.append(row)
        if len(rows) >= MAX_ROWS:
            break
    return [h for h in headers if h], rows


def distinct_values(rows: list[dict], mapping: dict[str, str], fields: tuple[str, ...] = ("stage", "priority", "health")) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for header, field in mapping.items():
        if field in fields:
            values = sorted({(r.get(header) or "").strip() for r in rows if (r.get(header) or "").strip()})
            out[field] = values[:40]
    return out


def normalize_stage(value: str, valid: list[str], value_map: dict[str, str] | None = None) -> tuple[str | None, str | None]:
    v = value.strip()
    if not v:
        return None, None
    if value_map and v in value_map:
        v = value_map[v]
    for s in valid:
        if s.lower() == v.lower():
            return s, None
    key = v.lower()
    if key in STATE_WORDS:
        return None, STATE_WORDS[key]
    if key in STAGE_WORDS and STAGE_WORDS[key] in valid:
        return STAGE_WORDS[key], None
    raise ValueError(f"Unknown stage '{value}'")


def normalize_enum(value: str, words: dict[str, str], label: str, value_map: dict[str, str] | None = None) -> str | None:
    v = value.strip()
    if not v:
        return None
    if value_map and v in value_map:
        v = value_map[v]
    canonical = words.get(v.lower())
    if canonical:
        return canonical
    for c in set(words.values()):
        if c.lower() == v.lower():
            return c
    raise ValueError(f"Unknown {label} '{value}'")


def normalize_date(value: str) -> str | None:
    v = value.strip()
    if not v:
        return None
    try:
        if re.match(r"^\d{4}-\d{2}-\d{2}", v):
            return date.fromisoformat(v[:10]).isoformat()
        return dateparser.parse(v, dayfirst=True).date().isoformat()
    except (ValueError, OverflowError, dateparser.ParserError):
        raise ValueError(f"Unrecognised date '{value}'")


def normalize_row(db: Session, row: dict, mapping: dict[str, str], value_maps: dict[str, dict[str, str]], people_by_name: dict[str, str], valid_stages: list[str]) -> tuple[dict, list[str]]:
    out: dict[str, Any] = {}
    errors: list[str] = []
    for header, field in mapping.items():
        if not field:
            continue
        raw = (row.get(header) or "").strip()
        if raw == "":
            continue
        try:
            if field == "stage":
                stage, state = normalize_stage(raw, valid_stages, value_maps.get("stage"))
                if stage:
                    out["stage"] = stage
                if state:
                    out["state"] = state
            elif field == "priority":
                out["priority"] = normalize_enum(raw, PRIORITY_WORDS, "priority", value_maps.get("priority"))
            elif field == "health":
                out["health"] = normalize_enum(raw, HEALTH_WORDS, "health", value_maps.get("health"))
            elif field == "target_date":
                out["target_date"] = normalize_date(raw)
            elif field == "owner_id":
                person = people_by_name.get(raw.lower())
                if not person:
                    raise ValueError(f"Unknown person '{raw}'")
                out["owner_id"] = person
            elif field == "rank":
                out["rank"] = int(float(raw))
            else:
                out[field] = raw
        except ValueError as exc:
            errors.append(f"{field}: {exc}")
    return out, errors


def plan_import(db: Session, mapping: dict[str, str], value_maps: dict[str, dict[str, str]], rows: list[dict]) -> dict:
    """Validate rows and describe what committing would create or change. Pure read."""
    valid_stages = stage_names(db)
    people = {r.name.lower(): r.id for r in db.query(Resource).all()}
    by_id = {c.id: c for c in db.query(UseCase).all()}
    by_name = {c.name.strip().lower(): c for c in by_id.values()}
    plan: list[dict] = []
    seen_names: set[str] = set()
    for index, row in enumerate(rows[:MAX_ROWS]):
        values, errors = normalize_row(db, row, mapping, value_maps, people, valid_stages)
        row_id = (values.pop("id", None) or "").strip() if "id" in values else ""
        name = (values.get("name") or "").strip()
        match = by_id.get(row_id) if row_id else None
        if match is None and name:
            match = by_name.get(name.lower())
        if not name and match is None:
            errors.append("name: a name (or a matching ID) is required")
        key = (match.id if match else name.lower())
        if key in seen_names:
            errors.append("duplicate of an earlier row in this file")
        seen_names.add(key)
        entry = {"row": index + 2, "values": values, "errors": errors, "match_id": match.id if match else None, "match_name": match.name if match else None, "action": "update" if match else "create"}
        if match is not None:
            diffs = []
            for field, new in values.items():
                if field in ("stage", "state"):
                    current = match.stage if field == "stage" else match.state
                elif field.startswith("cf."):
                    current = (match.custom_fields or {}).get(field[3:])
                elif field == "target_date":
                    current = match.target_date.isoformat() if match.target_date else None
                else:
                    current = getattr(match, field, None)
                if (current or "") != (new or ""):
                    diffs.append({"field": field, "before": current, "after": new})
            entry["diffs"] = diffs
            if not diffs and not errors:
                entry["action"] = "unchanged"
        plan.append(entry)
    summary = {
        "create": sum(1 for p in plan if p["action"] == "create" and not p["errors"]),
        "update": sum(1 for p in plan if p["action"] == "update" and not p["errors"]),
        "unchanged": sum(1 for p in plan if p["action"] == "unchanged"),
        "invalid": sum(1 for p in plan if p["errors"]),
    }
    return {"rows": plan, "summary": summary, "valid": summary["invalid"] == 0}


def plan_to_ops(db: Session, plan: dict) -> list[dict]:
    ops: list[dict] = []
    for entry in plan["rows"]:
        if entry["errors"] or entry["action"] == "unchanged":
            continue
        values = dict(entry["values"])
        stage = values.pop("stage", None)
        state = values.pop("state", None)
        if entry["action"] == "create":
            fields = dict(values)
            ops.append({"op": "create_use_case", "fields": fields, "stage": stage or "Intake"})
            continue
        case = db.get(UseCase, entry["match_id"])
        fields = {}
        before = {}
        for field, new in values.items():
            if field.startswith("cf."):
                before[field] = (case.custom_fields or {}).get(field[3:])
            elif field == "target_date":
                before[field] = case.target_date.isoformat() if case.target_date else None
            else:
                before[field] = getattr(case, field, None)
            fields[field] = new
        if fields:
            ops.append({"op": "update_use_case", "id": case.id, "fields": fields, "before": before})
        if stage and stage != case.stage:
            ops.append({"op": "set_stage", "id": case.id, "stage": stage, "reason": "Imported from spreadsheet"})
        if state and state != case.state:
            ops.append({"op": "set_state", "id": case.id, "state": state, "reason": "Imported from spreadsheet"})
    return ops


EXPORT_COLUMNS = [
    ("name", "Name"), ("stage", "Stage"), ("state", "State"), ("priority", "Priority"), ("health", "Health"),
    ("owner_name", "Delivery lead"), ("sponsor", "Sponsor"), ("target_date", "Target date"), ("next_milestone", "Next milestone"),
    ("days_in_stage", "Days in stage"), ("progress_done", "Steps done"), ("progress_total", "Steps total"), ("summary", "Summary"),
]


def safe_cell(value):
    """Stop text that Excel would evaluate as a formula from being stored as one."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _style_header(ws, widths: list[int]) -> None:
    fill = PatternFill("solid", fgColor="0F6B5C")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = fill
        cell.alignment = Alignment(vertical="center")
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def export_xlsx(db: Session, ids: list[str] | None = None, columns: list[str] | None = None) -> bytes:
    rows = portfolio_rows(db)
    if ids:
        wanted = set(ids)
        rows = [r for r in rows if r["id"] in wanted]
    custom = db.query(CustomFieldDef).order_by(CustomFieldDef.label).all()
    cols = [(k, label) for k, label in EXPORT_COLUMNS if not columns or k in columns]
    cols += [(f"cf.{c.key}", c.label) for c in custom if not columns or f"cf.{c.key}" in columns]
    wb = Workbook()
    ws = wb.active
    ws.title = "Portfolio"
    ws.append(["ID", *[label for _, label in cols]])
    for r in rows:
        values = []
        for key, _ in cols:
            values.append((r["custom_fields"] or {}).get(key[3:], "") if key.startswith("cf.") else r.get(key, ""))
        ws.append([r["id"], *values])
    _style_header(ws, [38, *[22 if k not in ("summary", "next_milestone") else 48 for k, _ in cols]])
    people = {r.id: r.name for r in db.query(Resource).all()}
    names = {c.id: c.name for c in db.query(UseCase).all()}
    ws2 = wb.create_sheet("Actions")
    ws2.append(["Use case", "Action", "State", "Owner", "Due"])
    for a in db.query(ActionItem).order_by(ActionItem.due):
        if ids and a.use_case_id not in ids:
            continue
        ws2.append([names.get(a.use_case_id, ""), a.name, a.state, people.get(a.owner_id or "", ""), a.due.isoformat() if a.due else ""])
    _style_header(ws2, [32, 50, 16, 22, 14])
    ws3 = wb.create_sheet("Dependencies")
    ws3.append(["Dependency", "Status", "Owner", "Use cases", "Next action"])
    for d in db.query(Dependency).order_by(Dependency.name):
        ws3.append([d.name, d.status, people.get(d.owner_id or "", ""), ", ".join(names.get(i, i) for i in d.use_case_ids or []), d.next_action])
    _style_header(ws3, [34, 14, 22, 44, 50])
    ws4 = wb.create_sheet("Effort")
    ws4.append(["Week", "Person", "Use case", "Kind", "Days", "Note"])
    for e in db.query(EffortEntry).order_by(EffortEntry.week):
        ws4.append([e.week.isoformat(), people.get(e.resource_id, ""), names.get(e.use_case_id or "", ""), e.kind, e.days, e.note])
    _style_header(ws4, [14, 24, 32, 10, 8, 40])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
