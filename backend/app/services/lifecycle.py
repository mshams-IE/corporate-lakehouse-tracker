from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from app.models import (
    ActionItem,
    ChecklistItem,
    ChecklistStatus,
    Dependency,
    Health,
    LifecycleStage,
    UseCase,
    UseCaseState,
    WorkspaceMeta,
)
from app.services.audit import log_change
from app.services.lifecycle_defaults import (
    DEFAULT_THRESHOLDS,
    FIELD_LABELS,
    STAGE_EXIT_FIELDS,
    STAGE_ORDER,
    STAGE_SLA_DAYS,
    checklist_for_stage,
)

NO_CHECKLIST_GATE = ("Intake", "Qualify")


class GateError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def touch(uc: UseCase, now: datetime | None = None) -> None:
    uc.updated_at = now or now_utc()


def ensure_lifecycle_stages(db: Session) -> None:
    existing = {s.name for s in db.query(LifecycleStage).all()}
    for i, name in enumerate(STAGE_ORDER):
        if name in existing:
            continue
        db.add(
            LifecycleStage(
                name=name,
                sort_order=i,
                sla_days=STAGE_SLA_DAYS.get(name),
                required_exit_fields=STAGE_EXIT_FIELDS.get(name, []),
                checklist_template=[{"title": t, "hint": h} for t, h in checklist_for_stage(name)],
            )
        )
    db.commit()


def stage_rows(db: Session) -> list[LifecycleStage]:
    return db.query(LifecycleStage).order_by(LifecycleStage.sort_order).all()


def stage_names(db: Session) -> list[str]:
    rows = stage_rows(db)
    return [r.name for r in rows] or list(STAGE_ORDER)


def get_thresholds(db: Session) -> dict:
    ws = db.query(WorkspaceMeta).first()
    custom = (ws.settings or {}).get("thresholds", {}) if ws else {}
    merged = dict(DEFAULT_THRESHOLDS)
    for key, value in custom.items():
        if key in merged and isinstance(value, (int, float)) and value >= 0:
            merged[key] = value
    return merged


def seed_checklist_for_use_case(db: Session, use_case: UseCase) -> int:
    """Add missing checklist items from the stage templates; never duplicates (stage, title)."""
    db.flush()
    existing = {
        (stage, title)
        for stage, title in db.query(ChecklistItem.stage, ChecklistItem.title).filter(
            ChecklistItem.use_case_id == use_case.id
        )
    }
    added = 0
    for stage in stage_rows(db):
        for order, item in enumerate(stage.checklist_template or []):
            title = item.get("title", "").strip()
            if not title or (stage.name, title) in existing:
                continue
            db.add(
                ChecklistItem(
                    use_case_id=use_case.id,
                    stage=stage.name,
                    title=title,
                    hint=item.get("hint", ""),
                    sort_order=order,
                    status=ChecklistStatus.Open.value,
                )
            )
            existing.add((stage.name, title))
            added += 1
    return added


def _item_score(item: ChecklistItem) -> tuple:
    return (
        item.status != ChecklistStatus.Open.value,
        bool(item.notes),
        bool(item.evidence),
        bool(item.owner_id),
        bool(item.due),
    )


def dedupe_checklists(db: Session) -> int:
    """Remove duplicated (use case, stage, title) rows, keeping the most informative one."""
    groups: dict[tuple, list[ChecklistItem]] = {}
    for item in db.query(ChecklistItem).all():
        groups.setdefault((item.use_case_id, item.stage, item.title), []).append(item)
    removed = 0
    for items in groups.values():
        if len(items) < 2:
            continue
        items.sort(key=_item_score, reverse=True)
        keep = items[0]
        for dup in items[1:]:
            for action in db.query(ActionItem).filter(ActionItem.checklist_item_id == dup.id):
                action.checklist_item_id = keep.id
            db.delete(dup)
            removed += 1
    db.commit()
    return removed


def gate_errors(db: Session, uc: UseCase) -> list[str]:
    row = db.query(LifecycleStage).filter(LifecycleStage.name == uc.stage).first()
    fields = row.required_exit_fields if row else STAGE_EXIT_FIELDS.get(uc.stage, [])
    errors: list[str] = []
    for name in fields or []:
        value = getattr(uc, name, None)
        if not value:
            errors.append(f"Missing required field: {FIELD_LABELS.get(name, name)}")
    if uc.stage not in NO_CHECKLIST_GATE:
        open_items = [
            c for c in uc.checklist_items if c.stage == uc.stage and c.status == ChecklistStatus.Open.value
        ]
        if open_items:
            errors.append(f"{len(open_items)} checklist item(s) still open for {uc.stage}")
    if uc.stage == "Deploy":
        open_deps = [d for d in db.query(Dependency).filter(Dependency.status != "Closed") if uc.id in (d.use_case_ids or [])]
        if open_deps:
            errors.append(f"{len(open_deps)} open dependenc{'y' if len(open_deps) == 1 else 'ies'} must be closed or overridden")
    return errors


def next_stage(db: Session, current: str) -> str | None:
    names = stage_names(db)
    if current not in names:
        return None
    idx = names.index(current)
    return names[idx + 1] if idx + 1 < len(names) else None


@dataclass
class HealthContext:
    today: date
    now: datetime
    thresholds: dict
    sla: dict[str, int | None]
    open_deps: dict[str, list[Dependency]] = field(default_factory=dict)
    overdue_actions: dict[str, int] = field(default_factory=dict)


def build_health_context(db: Session, today: date | None = None, now: datetime | None = None) -> HealthContext:
    now = now or now_utc()
    today = today or now.date()
    deps: dict[str, list[Dependency]] = {}
    for dep in db.query(Dependency).filter(Dependency.status != "Closed"):
        for case_id in dep.use_case_ids or []:
            deps.setdefault(case_id, []).append(dep)
    overdue: dict[str, int] = {}
    for action in db.query(ActionItem).filter(
        ActionItem.due.is_not(None), ActionItem.due < today, ActionItem.state.notin_(["Done", "Not applicable"])
    ):
        overdue[action.use_case_id] = overdue.get(action.use_case_id, 0) + 1
    return HealthContext(
        today=today,
        now=now,
        thresholds=get_thresholds(db),
        sla={r.name: r.sla_days for r in stage_rows(db)},
        open_deps=deps,
        overdue_actions=overdue,
    )


def days_in_stage(uc: UseCase, now: datetime) -> int:
    entered = aware(uc.stage_entered_at)
    return (now - entered).days if entered else 0


def suggest_health(uc: UseCase, ctx: HealthContext) -> tuple[str, list[str]]:
    reasons: list[str] = []
    if uc.state == UseCaseState.OnHold.value:
        return Health.AtRisk.value, ["On hold"]
    if uc.state == UseCaseState.Rejected.value:
        return uc.health, []
    severe = False
    if uc.target_date and uc.target_date < ctx.today:
        late = (ctx.today - uc.target_date).days
        reasons.append(f"Target date passed {late} day(s) ago")
        severe = severe or late > 14
    sla = ctx.sla.get(uc.stage)
    in_stage = days_in_stage(uc, ctx.now)
    if sla and in_stage > sla:
        reasons.append(f"{in_stage} days in {uc.stage} (SLA {sla})")
    updated = aware(uc.updated_at)
    stale = ctx.thresholds["stale_days"]
    if updated and uc.stage != "Live" and (ctx.now - updated).days >= stale:
        reasons.append(f"No update for {(ctx.now - updated).days} days")
    if ctx.overdue_actions.get(uc.id):
        reasons.append(f"{ctx.overdue_actions[uc.id]} overdue action(s)")
    aging = [
        d
        for d in ctx.open_deps.get(uc.id, [])
        if (ctx.now - (aware(d.opened_at) or ctx.now)).days > ctx.thresholds["dependency_age_days"]
    ]
    if aging:
        reasons.append(f"{len(aging)} dependency(ies) open over {int(ctx.thresholds['dependency_age_days'])} days")
    if not reasons:
        return Health.OnTrack.value, []
    if (aging and len(reasons) > 1) or severe:
        return Health.Blocked.value, reasons
    return Health.AtRisk.value, reasons


def _move(db: Session, uc: UseCase, target: str, who: str, reason: str, errors: list[str], label: str) -> str:
    before = uc.stage
    uc.stage = target
    uc.stage_entered_at = now_utc()
    uc.version += 1
    touch(uc)
    seed_checklist_for_use_case(db, uc)
    change = {"path": f"use_cases/{uc.id}/stage", "before": before, "after": target}
    if errors:
        change["overridden_gate"] = errors
    log_change(db, who, f"{label} {uc.name}: {before} to {target}", [change], reason=reason)
    return target


def change_stage(db: Session, uc: UseCase, target: str, who: str, override_reason: str | None = None) -> str:
    names = stage_names(db)
    if target not in names:
        raise ValueError(f"Unknown stage {target}")
    if uc.state != UseCaseState.Active.value:
        raise ValueError("Resume the use case before changing its stage.")
    if target == uc.stage:
        raise ValueError("Use case is already in that stage.")
    reason = (override_reason or "").strip()
    cur, new = names.index(uc.stage) if uc.stage in names else 0, names.index(target)
    if new < cur:
        if not reason:
            raise ValueError("Moving a use case back requires a reason.")
        return _move(db, uc, target, who, reason, [], "Moved back")
    errors = gate_errors(db, uc)
    if new > cur + 1:
        errors = errors or []
        if not reason:
            raise GateError(errors + ["Skipping stages requires a recorded override reason."])
        return _move(db, uc, target, who, reason, errors, "Skipped ahead")
    if errors and not reason:
        raise GateError(errors)
    return _move(db, uc, target, who, reason, errors, "Advanced")


def advance_stage(db: Session, uc: UseCase, who: str, override_reason: str | None = None) -> str:
    nxt = next_stage(db, uc.stage)
    if not nxt:
        raise ValueError("Use case is already at the final stage.")
    return change_stage(db, uc, nxt, who, override_reason)


def set_state(db: Session, uc: UseCase, state: str, who: str, reason: str = "") -> str:
    valid = [s.value for s in UseCaseState]
    if state not in valid:
        raise ValueError(f"Unknown state {state}")
    if state == uc.state:
        raise ValueError(f"Use case is already {state}.")
    if state != UseCaseState.Active.value and not reason.strip():
        raise ValueError("Pausing or rejecting a use case requires a reason.")
    before = uc.state
    uc.state = state
    uc.state_reason = reason.strip() if state != UseCaseState.Active.value else ""
    if state == UseCaseState.Active.value:
        uc.stage_entered_at = now_utc()
    uc.version += 1
    touch(uc)
    verb = {"Active": "Resumed", "On hold": "Paused", "Rejected": "Rejected"}[state]
    log_change(
        db,
        who,
        f"{verb} {uc.name}",
        [{"path": f"use_cases/{uc.id}/state", "before": before, "after": state}],
        reason=reason,
    )
    return state
