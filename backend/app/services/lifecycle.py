from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from app.models import ChecklistItem, ChecklistStatus, Health, LifecycleStage, UseCase, UseCaseState
from app.services.lifecycle_defaults import (
    STAGE_EXIT_FIELDS,
    STAGE_ORDER,
    STAGE_SLA_DAYS,
    checklist_for_stage,
)


def ensure_lifecycle_stages(db: Session) -> None:
    if db.query(LifecycleStage).count():
        return
    for i, name in enumerate(STAGE_ORDER):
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


def seed_checklist_for_use_case(db: Session, use_case: UseCase) -> None:
    existing = {c.title for c in use_case.checklist_items}
    for stage in STAGE_ORDER:
        for order, (title, hint) in enumerate(checklist_for_stage(stage)):
            if title in existing:
                continue
            db.add(
                ChecklistItem(
                    use_case_id=use_case.id,
                    stage=stage,
                    title=title,
                    hint=hint,
                    sort_order=order,
                    status=ChecklistStatus.Open.value,
                )
            )


def next_stage(current: str) -> str | None:
    try:
        idx = STAGE_ORDER.index(current)
    except ValueError:
        return None
    if idx + 1 >= len(STAGE_ORDER):
        return None
    return STAGE_ORDER[idx + 1]


def gate_errors(use_case: UseCase, stage_row: LifecycleStage | None) -> list[str]:
    errors: list[str] = []
    fields = (stage_row.required_exit_fields if stage_row else STAGE_EXIT_FIELDS.get(use_case.stage, []))
    for field in fields:
        val = getattr(use_case, field, None) if field != "commission" else use_case.commission
        if not val:
            errors.append(f"Missing required field: {field}")
    stage_items = [c for c in use_case.checklist_items if c.stage == use_case.stage]
    open_required = [c for c in stage_items if c.status == ChecklistStatus.Open.value]
    if open_required and use_case.stage not in ("Intake", "Qualify"):
        errors.append(f"{len(open_required)} checklist item(s) still open for {use_case.stage}")
    return errors


def suggest_health(use_case: UseCase, today: date | None = None) -> str:
    today = today or date.today()
    if use_case.state == UseCaseState.OnHold.value:
        return Health.AtRisk.value
    if use_case.target_date and use_case.target_date < today:
        return Health.AtRisk.value
    stage_row = None
    if use_case.stage_entered_at:
        entered = use_case.stage_entered_at
        if entered.tzinfo is None:
            entered = entered.replace(tzinfo=timezone.utc)
        days_in = (datetime.now(timezone.utc) - entered).days
        sla = STAGE_SLA_DAYS.get(use_case.stage)
        if sla and days_in > sla:
            return Health.AtRisk.value
    return Health.OnTrack.value


def advance_stage(db: Session, use_case: UseCase, override_reason: str | None = None) -> str:
    nxt = next_stage(use_case.stage)
    if not nxt:
        raise ValueError("Use case is already at the final stage.")
    stage_row = db.query(LifecycleStage).filter(LifecycleStage.name == use_case.stage).first()
    errors = gate_errors(use_case, stage_row)
    if errors and not override_reason:
        raise ValueError("; ".join(errors))
    use_case.stage = nxt
    use_case.stage_entered_at = datetime.now(timezone.utc)
    use_case.version += 1
    seed_checklist_for_use_case(db, use_case)
    return nxt