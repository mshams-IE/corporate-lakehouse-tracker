"""Validated create/update helpers shared by REST endpoints, change sets, imports and the Copilot."""

from datetime import date, datetime, timedelta
from typing import Any, Callable

from fastapi.encoders import jsonable_encoder
from sqlalchemy.orm import Session

from app.models import (
    ActionItem,
    ChecklistItem,
    CustomFieldDef,
    Dependency,
    EffortEntry,
    Health,
    Priority,
    Resource,
    UseCase,
    new_id,
)
from app.services.lifecycle import now_utc, seed_checklist_for_use_case, stage_names, touch

ACTION_STATES = ["Not started", "In progress", "In review", "Blocked", "Done", "Not applicable"]
CHECKLIST_STATUSES = ["Open", "Done", "N/A"]
DEPENDENCY_STATUSES = ["Open", "In progress", "Closed"]
EFFORT_KINDS = ["Actual", "Planned"]
DATE_TYPES = ["Target", "Agreed"]

Validator = Callable[[Session, Any], Any]


class ConflictError(ValueError):
    pass


def parse_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        raise ValueError(f"Invalid date: {value!r} (use YYYY-MM-DD)")


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def text(maxlen: int = 4000, required: bool = False) -> Validator:
    def v(_db: Session, value: Any) -> str:
        s = "" if value is None else str(value).strip()
        if required and not s:
            raise ValueError("A value is required")
        if len(s) > maxlen:
            raise ValueError(f"Too long (max {maxlen} characters)")
        return s

    return v


def enum(values: list[str]) -> Validator:
    def v(_db: Session, value: Any) -> str:
        if value not in values:
            raise ValueError(f"Must be one of: {', '.join(values)}")
        return value

    return v


def resource_ref(db: Session, value: Any) -> str | None:
    if value in (None, ""):
        return None
    if not db.get(Resource, str(value)):
        raise ValueError(f"Unknown person {value}")
    return str(value)


def required_resource(db: Session, value: Any) -> str:
    ref = resource_ref(db, value)
    if not ref:
        raise ValueError("A person is required")
    return ref


def date_or_none(_db: Session, value: Any) -> date | None:
    return parse_date(value)


def int_or_none(_db: Session, value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError("Must be a whole number")


def non_negative_float(_db: Session, value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("Must be a number")
    if number < 0 or number > 1000:
        raise ValueError("Must be between 0 and 1000")
    return number


def week_value(_db: Session, value: Any) -> date:
    d = parse_date(value)
    if d is None:
        raise ValueError("A week is required")
    return monday(d)


def commission_value(_db: Session, value: Any) -> dict | None:
    if value in (None, {}, ""):
        return None
    if not isinstance(value, dict):
        raise ValueError("Commissioning record must be an object")
    out = {k: str(v)[:2000] for k, v in value.items() if k in ("date", "authority", "test", "accept", "handover", "exceptions")}
    return out or None


def use_case_ids_value(db: Session, value: Any) -> list[str]:
    if not isinstance(value, list):
        raise ValueError("Must be a list of use case IDs")
    ids = list(dict.fromkeys(str(v) for v in value))
    known = {r[0] for r in db.query(UseCase.id).filter(UseCase.id.in_(ids))} if ids else set()
    missing = [i for i in ids if i not in known]
    if missing:
        raise ValueError(f"Unknown use case: {', '.join(missing)}")
    return ids


def use_case_ref(db: Session, value: Any) -> str | None:
    if value in (None, ""):
        return None
    if not db.get(UseCase, str(value)):
        raise ValueError(f"Unknown use case {value}")
    return str(value)


USE_CASE_FIELDS: dict[str, Validator] = {
    "name": text(256, required=True),
    "summary": text(),
    "priority": enum([p.value for p in Priority]),
    "health": enum([h.value for h in Health]),
    "owner_id": resource_ref,
    "sponsor": text(256),
    "target_date": date_or_none,
    "date_type": enum(DATE_TYPES),
    "next_milestone": text(),
    "requested": text(),
    "offered": text(),
    "agreed": text(),
    "conditions": text(),
    "rank": int_or_none,
    "commission": commission_value,
}
CHECKLIST_FIELDS: dict[str, Validator] = {
    "status": enum(CHECKLIST_STATUSES),
    "notes": text(),
    "evidence": text(),
    "owner_id": resource_ref,
    "due": date_or_none,
}
ACTION_FIELDS: dict[str, Validator] = {
    "name": text(400, required=True),
    "state": enum(ACTION_STATES),
    "owner_id": resource_ref,
    "due": date_or_none,
    "evidence": text(),
}
DEPENDENCY_FIELDS: dict[str, Validator] = {
    "name": text(256, required=True),
    "owner_id": resource_ref,
    "status": enum(DEPENDENCY_STATUSES),
    "delivery_step": text(128),
    "next_action": text(),
    "evidence": text(),
    "use_case_ids": use_case_ids_value,
}
EFFORT_FIELDS: dict[str, Validator] = {
    "resource_id": required_resource,
    "use_case_id": use_case_ref,
    "step": text(128),
    "week": week_value,
    "kind": enum(EFFORT_KINDS),
    "days": non_negative_float,
    "note": text(),
}
RESOURCE_FIELDS: dict[str, Validator] = {
    "name": text(128, required=True),
    "team": text(128),
    "role_label": text(64),
    "capacity_per_week": non_negative_float,
}

ENTITY_FIELDS: dict[str, dict[str, Validator]] = {
    "use_case": USE_CASE_FIELDS,
    "checklist": CHECKLIST_FIELDS,
    "action": ACTION_FIELDS,
    "dependency": DEPENDENCY_FIELDS,
    "effort": EFFORT_FIELDS,
    "resource": RESOURCE_FIELDS,
}
ENTITY_MODELS = {
    "use_case": UseCase,
    "checklist": ChecklistItem,
    "action": ActionItem,
    "dependency": Dependency,
    "effort": EffortEntry,
    "resource": Resource,
}
ENTITY_PATHS = {
    "use_case": "use_cases",
    "checklist": "checklist_items",
    "action": "action_items",
    "dependency": "dependencies",
    "effort": "effort_entries",
    "resource": "resources",
}


def _custom_value(db: Session, key: str, value: Any) -> Any:
    if not db.query(CustomFieldDef).filter(CustomFieldDef.key == key).first():
        raise ValueError(f"Unknown custom field {key}")
    if value is None or isinstance(value, (int, float, bool)):
        return value
    s = str(value).strip()
    if len(s) > 1000:
        raise ValueError("Custom field value too long")
    return s


def _same(a: Any, b: Any) -> bool:
    return jsonable_encoder(a) == jsonable_encoder(b) or (a in (None, "") and b in (None, ""))


def update_record(
    db: Session,
    kind: str,
    obj: Any,
    fields: dict[str, Any],
    *,
    before: dict[str, Any] | None = None,
    expected_version: int | None = None,
) -> list[dict]:
    spec = ENTITY_FIELDS[kind]
    path = f"{ENTITY_PATHS[kind]}/{obj.id}"
    if expected_version is not None and getattr(obj, "version", None) != expected_version:
        raise ConflictError("Version conflict: this record changed since you loaded it.")
    changes: list[dict] = []
    custom_updates: dict[str, Any] = {}
    prepared: list[tuple[str, Any]] = []
    for name, raw in fields.items():
        if kind == "use_case" and name.startswith("cf."):
            key = name[3:]
            custom_updates[key] = _custom_value(db, key, raw)
            continue
        if name not in spec:
            raise ValueError(f"Field '{name}' cannot be edited here")
        try:
            prepared.append((name, spec[name](db, raw)))
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}")
    if kind == "use_case" and "custom_fields" in fields:
        raise ValueError("Use cf.<key> to edit custom fields")
    if kind == "checklist":
        status = dict(prepared).get("status")
        notes = dict(prepared).get("notes", obj.notes)
        if status == "N/A" and not notes:
            raise ValueError("status: Enter the reason this step is not applicable in notes")
    if before is not None:
        for name, _ in prepared:
            if name not in before:
                raise ValueError(f"A before-value is required for {name}")
            if not _same(getattr(obj, name), before[name]):
                raise ConflictError(f"{name} changed since the proposal was made (now {getattr(obj, name)!r})")
        for key in custom_updates:
            if f"cf.{key}" not in before:
                raise ValueError(f"A before-value is required for cf.{key}")
            if not _same((obj.custom_fields or {}).get(key), before[f"cf.{key}"]):
                raise ConflictError(f"cf.{key} changed since the proposal was made")
    for name, value in prepared:
        current = getattr(obj, name)
        if _same(current, value):
            continue
        setattr(obj, name, value)
        changes.append({"path": f"{path}/{name}", "before": current, "after": value})
    if custom_updates:
        current_map = dict(obj.custom_fields or {})
        for key, value in custom_updates.items():
            if _same(current_map.get(key), value):
                continue
            changes.append({"path": f"{path}/cf.{key}", "before": current_map.get(key), "after": value})
            current_map[key] = value
        obj.custom_fields = current_map
    if changes:
        if hasattr(obj, "version"):
            obj.version = (obj.version or 1) + 1
        owner_case = obj if kind == "use_case" else db.get(UseCase, getattr(obj, "use_case_id", None) or "")
        if owner_case is not None:
            touch(owner_case)
        if kind == "checklist":
            changes = [{**c, "path": c["path"].replace(path, f"use_cases/{obj.use_case_id}/checklist/{obj.id}")} for c in changes]
        if kind == "action":
            changes = [{**c, "path": c["path"].replace(path, f"use_cases/{obj.use_case_id}/actions/{obj.id}")} for c in changes]
    return changes


def _validated(db: Session, kind: str, fields: dict[str, Any], required: list[str]) -> dict[str, Any]:
    spec = ENTITY_FIELDS[kind]
    out: dict[str, Any] = {}
    for name, raw in fields.items():
        if name not in spec:
            raise ValueError(f"Field '{name}' cannot be set here")
        try:
            out[name] = spec[name](db, raw)
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}")
    for name in required:
        if name not in out:
            raise ValueError(f"{name} is required")
    return out


def create_use_case(db: Session, fields: dict[str, Any], *, stage: str = "Intake") -> tuple[UseCase, list[dict]]:
    fields = dict(fields)
    custom = {k[3:]: _custom_value(db, k[3:], fields.pop(k)) for k in list(fields) if k.startswith("cf.")}
    clean = _validated(db, "use_case", fields, ["name"])
    if stage not in stage_names(db):
        raise ValueError(f"Unknown stage {stage}")
    uc = UseCase(id=new_id(), stage=stage, stage_entered_at=now_utc(), custom_fields=custom, **clean)
    db.add(uc)
    seed_checklist_for_use_case(db, uc)
    return uc, [{"path": f"use_cases/{uc.id}", "before": None, "after": uc.name}]


def create_checklist_item(db: Session, uc: UseCase, stage: str, title: str, hint: str = "") -> ChecklistItem:
    title = title.strip()
    if not title:
        raise ValueError("A title is required")
    if stage not in stage_names(db):
        raise ValueError(f"Unknown stage {stage}")
    db.flush()
    if db.query(ChecklistItem).filter_by(use_case_id=uc.id, stage=stage, title=title).first():
        raise ConflictError("That checklist item already exists in this stage")
    count = db.query(ChecklistItem).filter_by(use_case_id=uc.id, stage=stage).count()
    item = ChecklistItem(id=new_id(), use_case_id=uc.id, stage=stage, title=title[:256], hint=hint, sort_order=count)
    db.add(item)
    touch(uc)
    return item


def create_action(db: Session, use_case_id: str, fields: dict[str, Any], checklist_item_id: str | None = None) -> tuple[ActionItem, list[dict]]:
    uc = db.get(UseCase, use_case_id)
    if not uc:
        raise ValueError(f"Unknown use case {use_case_id}")
    clean = _validated(db, "action", fields, ["name"])
    if checklist_item_id:
        item = db.get(ChecklistItem, checklist_item_id)
        if not item or item.use_case_id != use_case_id:
            raise ValueError("Checklist item does not belong to this use case")
    action = ActionItem(id=new_id(), use_case_id=use_case_id, checklist_item_id=checklist_item_id or None, **clean)
    db.add(action)
    touch(uc)
    return action, [{"path": f"use_cases/{use_case_id}/actions/{action.id}", "before": None, "after": action.name}]


def create_dependency(db: Session, fields: dict[str, Any]) -> tuple[Dependency, list[dict]]:
    clean = _validated(db, "dependency", fields, ["name"])
    dep = Dependency(id=new_id(), opened_at=now_utc(), **clean)
    db.add(dep)
    return dep, [{"path": f"dependencies/{dep.id}", "before": None, "after": dep.name}]


def create_effort(db: Session, fields: dict[str, Any]) -> tuple[EffortEntry, list[dict]]:
    clean = _validated(db, "effort", fields, ["resource_id", "week", "kind", "days"])
    entry = EffortEntry(id=new_id(), **clean)
    db.add(entry)
    return entry, [{"path": f"effort_entries/{entry.id}", "before": None, "after": f"{entry.kind} {entry.days}d"}]


def create_resource(db: Session, fields: dict[str, Any]) -> tuple[Resource, list[dict]]:
    clean = _validated(db, "resource", fields, ["name"])
    res = Resource(id=new_id(), **clean)
    db.add(res)
    return res, [{"path": f"resources/{res.id}", "before": None, "after": res.name}]


def delete_record(db: Session, kind: str, obj: Any) -> list[dict]:
    path = f"{ENTITY_PATHS[kind]}/{obj.id}"
    label = getattr(obj, "name", None) or getattr(obj, "title", None) or obj.id
    if kind == "checklist":
        for action in db.query(ActionItem).filter(ActionItem.checklist_item_id == obj.id):
            action.checklist_item_id = None
    db.delete(obj)
    return [{"path": path, "before": label, "after": None}]
