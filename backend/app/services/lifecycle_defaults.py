"""Default lifecycle stages and checklist templates (unified pipeline)."""

from app.model_legacy import CHECKLIST, STEP_PROMPTS, REFERENCE

STAGE_ORDER = [
    "Intake",
    "Qualify",
    "Scope",
    "Discover",
    "Design",
    "Build",
    "Deploy",
    "Live",
]

INTAKE_ITEMS = [
    ("Capture request", "Who raised it, business outcome, and urgency"),
    ("Identify sponsor", "Named business sponsor and decision path"),
]

QUALIFY_ITEMS = [
    ("Fit to platform", "Align with lakehouse strategy and capacity"),
    ("Initial feasibility", "High-level source and consumer feasibility"),
]

SCOPE_ITEMS = [
    ("Negotiation record", "Requested, offered, and agreed scope"),
    ("Acceptance criteria", "Measurable outcomes for onboarding"),
    ("Target commitment", "Owner, sponsor, and delivery date"),
]

LIVE_ITEMS = [
    ("Production verification", "Evidence of production run"),
    ("Business acceptance", "Signed acceptance reference"),
    ("Operations handover", "Runbook and on-call owner"),
    ("Value check-in", "Confirm the business value delivered with the sponsor"),
]

LEGACY_STAGE_MAP = {
    "Discover": [CHECKLIST[i] for i in range(4)],
    "Design": [CHECKLIST[i] for i in range(4, 9)],
    "Build": [CHECKLIST[i] for i in range(9, 16)],
    "Deploy": [CHECKLIST[i] for i in range(16, 22)],
}

STAGE_SLA_DAYS = {
    "Intake": 7,
    "Qualify": 14,
    "Scope": 21,
    "Discover": 30,
    "Design": 45,
    "Build": 60,
    "Deploy": 30,
    "Live": None,
}

STAGE_EXIT_FIELDS = {
    "Intake": [],
    "Qualify": ["summary"],
    "Scope": ["owner_id", "sponsor", "agreed", "target_date"],
    "Discover": [],
    "Design": [],
    "Build": [],
    "Deploy": ["commission"],
    "Live": [],
}

FIELD_LABELS = {
    "name": "Name",
    "summary": "Summary",
    "owner_id": "Delivery lead",
    "sponsor": "Business sponsor",
    "agreed": "Agreed scope",
    "target_date": "Target date",
    "commission": "Commissioning record",
    "next_milestone": "Next milestone",
    "requested": "Business request",
    "offered": "Engineering offer",
    "conditions": "Open conditions",
}

DEFAULT_THRESHOLDS = {
    "stale_days": 14,
    "intake_days": 7,
    "target_warning_days": 7,
    "dependency_age_days": 14,
    "value_checkin_days": 90,
    "budget_alert_pct": 90,
    "capacity_weeks": 4,
}


def checklist_for_stage(stage: str) -> list[tuple[str, str]]:
    if stage == "Intake":
        return INTAKE_ITEMS
    if stage == "Qualify":
        return QUALIFY_ITEMS
    if stage == "Scope":
        return SCOPE_ITEMS
    if stage == "Live":
        return LIVE_ITEMS
    titles = LEGACY_STAGE_MAP.get(stage, [])
    out = []
    for title in titles:
        idx = CHECKLIST.index(title) if title in CHECKLIST else -1
        hint = STEP_PROMPTS[idx] if 0 <= idx < len(STEP_PROMPTS) else ""
        out.append((title, hint))
    return out


def default_blueprint() -> dict:
    return {
        "version": "1.0",
        "name": "Corporate Lakehouse reference",
        "notes": "Reference guidance supplied by the COE. Confirm deployed components per use case.",
        "groups": [{"id": g[0], "name": g[1], "items": list(g[2])} for g in REFERENCE],
    }