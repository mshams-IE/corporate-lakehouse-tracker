"""Demo workspace with dates relative to today. Loaded on request from Settings."""

from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import (
    ActionItem,
    AuditLog,
    ChecklistItem,
    Dependency,
    EffortEntry,
    MeetingReview,
    Report,
    Resource,
    Snapshot,
    UseCase,
    WorkspaceMeta,
    new_id,
)
from app.services.lifecycle import seed_checklist_for_use_case
from app.services.lifecycle_defaults import default_blueprint
from app.services.metrics import build_metrics, record_snapshot
from app.services.records import monday


def _ago(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


def _finish(db: Session, uc: UseCase, stage: str, done: int = 0) -> None:
    """Mark checklist items of earlier stages done, and `done` items of the current stage."""
    db.flush()
    order = ["Intake", "Qualify", "Scope", "Discover", "Design", "Build", "Deploy", "Live"]
    idx = order.index(stage)
    items = db.query(ChecklistItem).filter_by(use_case_id=uc.id).order_by(ChecklistItem.sort_order).all()
    remaining = done
    for item in items:
        pos = order.index(item.stage)
        if pos < idx:
            item.status = "Done"
        elif pos == idx and remaining > 0:
            item.status = "Done"
            remaining -= 1


def load_demo(db: Session, today: date | None = None) -> bool:
    if db.query(UseCase).count():
        return False
    today = today or date.today()
    ws = db.query(WorkspaceMeta).first() or WorkspaceMeta()
    ws.budget_person_days = 260
    ws.as_of = today
    ws.blueprint = ws.blueprint or default_blueprint()
    db.add(ws)

    people = {
        "ah": Resource(id="ah", name="Ahmed Hassan", team="Data Engineering", role_label="Engineer", capacity_per_week=5),
        "db": Resource(id="db", name="Daniyal Bashir", team="Data Engineering", role_label="Engineer", capacity_per_week=5),
        "sk": Resource(id="sk", name="Sara Khan", team="Platform", role_label="Architect", capacity_per_week=4),
        "of": Resource(id="of", name="Omar Farouk", team="Data Science", role_label="ML Engineer", capacity_per_week=5),
    }
    db.add_all(people.values())
    db.flush()

    def case(cid, name, summary, stage, *, priority="Medium", health="On track", owner=None, sponsor="", target=None, nxt="", age_in_stage=3, created=30, last_update=2, **extra):
        uc = UseCase(
            id=cid, name=name, summary=summary, stage=stage, priority=priority, health=health, owner_id=owner, sponsor=sponsor,
            target_date=today + timedelta(days=target) if target is not None else None, next_milestone=nxt,
            stage_entered_at=_ago(age_in_stage), created_at=_ago(created), updated_at=_ago(last_update),
            illustrative=True, **extra,
        )
        db.add(uc)
        seed_checklist_for_use_case(db, uc)
        return uc

    uc1 = case("uc1", "CRM document pipeline", "Make CRM documents available to lakehouse consumers.", "Build", priority="High", health="At risk", owner="ah", sponsor="VP Sales Operations", target=30, nxt="Reconcile reported ingestion activity with the Build milestone.", age_in_stage=48, created=120, last_update=16)
    uc2 = case("uc2", "Semantic search & MCP", "Deliver governed business access to semantic search.", "Deploy", priority="High", owner="db", sponsor="Head of Knowledge Management", target=12, nxt="Sign off monitoring and runbook.", age_in_stage=9, created=150)
    uc3 = case("uc3", "Standards document ingestion", "Ingest engineering standards into the development environment.", "Build", owner="sk", sponsor="Engineering Standards Office", target=-6, nxt="Finish quality tests on the second batch.", age_in_stage=35, created=90, last_update=5, health="On track")
    uc4 = case("uc4", "Global Optimizer", "Qualify the source data and business outcome for Global Optimizer.", "Discover", priority="High", owner="ah", sponsor="Supply Chain Director", target=75, nxt="Confirm source systems and data owners.", age_in_stage=10, created=40)
    uc5 = case("uc5", "MetaBrain data sources", "Agree the datasets and handover requirements for the MetaBrain team.", "Scope", requested="Make the required data available to the MetaBrain team.", offered="Curated Iceberg tables with a data contract.", age_in_stage=24, created=60, nxt="Agree scope and owner.", last_update=9)
    uc6 = case("uc6", "Automated business engagement", "Define the business engagement use case and its consumers.", "Qualify", sponsor="Chief of Staff", age_in_stage=6, created=14)
    uc7 = case("uc7", "Predictive maintenance feed", "Stream plant telemetry into the lakehouse for maintenance models.", "Live", owner="of", sponsor="Plant Operations", target=-110, age_in_stage=100, created=300, last_update=30,
               commission={"date": (today - timedelta(days=100)).isoformat(), "authority": "COE Release Board", "test": "Production run verified, 7 days of data", "accept": "Signed acceptance AC-2291", "handover": "Runbook RB-77, on-call: Platform"})
    case("uc8", "Supplier risk scoring", "Score suppliers on delivery and financial risk using procurement data.", "Intake", created=12, age_in_stage=12, last_update=12)
    uc9 = case("uc9", "Legacy KPI migration", "Move legacy KPI reports to governed lakehouse tables.", "Design", owner="db", state="On hold", state_reason="Waiting for the finance data owner to be reassigned.", age_in_stage=60, created=200, last_update=40)
    db.flush()

    _finish(db, uc1, "Build", 3)
    _finish(db, uc2, "Deploy", 4)
    _finish(db, uc3, "Build", 5)
    _finish(db, uc4, "Discover", 1)
    _finish(db, uc5, "Scope", 1)
    _finish(db, uc6, "Qualify", 1)
    _finish(db, uc7, "Live", 3)
    _finish(db, uc9, "Design", 2)

    # Illustrative architectures, so the Platform page shows which blocks each use case relies on.
    arch = {
        "uc1": ("Confirmed", [("source", "CRM"), ("source", "SAP"), ("ingest", "Cloudera DataFlow · NiFi"), ("store", "Iceberg on Ozone"), ("store", "Spark"), ("store", "Impala"), ("access", "Ranger"), ("access", "Iceberg MCP"), ("serve", "BI & Analytics"), ("serve", "Finance Agent")]),
        "uc2": ("Confirmed", [("source", "SharePoint"), ("source", "E-Standards"), ("ingest", "Cloudera DataFlow · NiFi"), ("ingest", "Cloudera AI embeddings"), ("store", "Context Search"), ("store", "OpenSearch"), ("access", "Ranger"), ("access", "Search MCP"), ("access", "Metadata MCP"), ("serve", "Arthur"), ("serve", "Engineering Agent")]),
        "uc3": ("Confirmed", [("source", "E-Standards"), ("ingest", "Cloudera DataFlow · NiFi"), ("ingest", "Cloudera AI embeddings"), ("store", "Iceberg on Ozone"), ("store", "OpenSearch"), ("access", "Search MCP"), ("serve", "Engineering Agent")]),
        "uc4": ("To confirm", [("source", "SAP"), ("source", "Co-Planner"), ("ingest", "Cloudera DataFlow · NiFi"), ("store", "Iceberg on Ozone"), ("store", "Spark"), ("store", "Impala"), ("access", "Iceberg MCP"), ("serve", "Planner Agent"), ("serve", "Cloudera AI")]),
        "uc5": ("Planned", [("source", "SAP"), ("store", "Iceberg on Ozone"), ("store", "Impala"), ("access", "Metadata MCP"), ("serve", "Cloudera AI")]),
        "uc7": ("Confirmed", [("source", "Corporate PI"), ("source", "Streaming source"), ("ingest", "Kafka"), ("ingest", "Flink"), ("store", "Iceberg on Ozone"), ("store", "Spark"), ("store", "Impala"), ("access", "Ranger"), ("access", "Atlas"), ("serve", "BI & Analytics"), ("serve", "Cloudera AI")]),
        "uc9": ("To confirm", [("source", "SAP"), ("store", "Iceberg on Ozone"), ("store", "Impala"), ("access", "Ranger"), ("serve", "BI & Analytics")]),
    }
    for uc in (uc1, uc2, uc3, uc4, uc5, uc7, uc9):
        status, parts = arch[uc.id]
        nodes = [{"id": f"{uc.id}-n{i}", "name": name, "group": group, "status": status} for i, (group, name) in enumerate(parts)]
        uc.architecture = {"name": uc.name, "status": "Approved" if uc.id in ("uc2", "uc7") else "Draft", "rev": 1, "environment": "Design", "nodes": nodes, "edges": [{"id": f"{a['id']}->{b['id']}", "from": a["id"], "to": b["id"], "label": ""} for a, b in zip(nodes, nodes[1:]) if a["group"] != b["group"]]}

    deps = [
        Dependency(id="b1", name="SAP BW access for CRM", owner_id=None, status="Open", delivery_step="Source Inventory", next_action="Confirm source access for the delivery team.", evidence="SteerCo update", use_case_ids=["uc1"], opened_at=_ago(26)),
        Dependency(id="b2", name="iPlant source access", owner_id="sk", status="In progress", delivery_step="Source Inventory", next_action="Confirm access with the iPlant source team.", use_case_ids=["uc3"], opened_at=_ago(18)),
        Dependency(id="b3", name="GPU quota for embedding jobs", owner_id="db", status="Open", delivery_step="Performance & Cost", next_action="Request additional GPU quota from platform operations.", use_case_ids=["uc2", "uc4"], opened_at=_ago(5)),
    ]
    db.add_all(deps)

    checklist_ids = {(i.use_case_id, i.title): i.id for i in db.query(ChecklistItem).all()}
    actions = [
        ("uc1", "Ingestion Jobs", "Re-run CRM backfill with watermark fix", "In progress", "ah", -4),
        ("uc1", "Data Quality Tests", "Add reconciliation test for document counts", "Not started", "ah", 6),
        ("uc3", "Data Quality Tests", "Review failed validation rules with the standards office", "In progress", "sk", -2),
        ("uc2", "Monitoring & Alerts", "Configure alert routing to the platform on-call", "In progress", "db", 4),
        ("uc2", "Runbook & On-call", "Publish runbook and agree escalation route", "Not started", "db", 8),
        ("uc4", "Source Inventory", "Interview supply chain data owners", "Not started", None, 10),
        ("uc5", "Negotiation record", "Draft the data contract proposal", "Not started", None, -1),
    ]
    for uc_id, title, name, state, owner, due in actions:
        db.add(ActionItem(id=new_id(), use_case_id=uc_id, checklist_item_id=checklist_ids.get((uc_id, title)), name=name, state=state, owner_id=owner, due=today + timedelta(days=due)))

    this_monday = monday(today)
    entries = [
        EffortEntry(id="open-ah", resource_id="ah", step="", week=this_monday - timedelta(weeks=1), kind="Actual", days=48, note="Opening balance", opening=True),
        EffortEntry(id="open-db", resource_id="db", step="", week=this_monday - timedelta(weeks=1), kind="Actual", days=44, note="Opening balance", opening=True),
        EffortEntry(id="open-sk", resource_id="sk", step="", week=this_monday - timedelta(weeks=1), kind="Actual", days=31, note="Opening balance", opening=True),
        EffortEntry(id="open-of", resource_id="of", step="", week=this_monday - timedelta(weeks=1), kind="Actual", days=26, note="Opening balance", opening=True),
    ]
    plan = [("ah", "uc1", 0, 3), ("ah", "uc4", 0, 3), ("ah", "uc1", 1, 3), ("ah", "uc4", 1, 2), ("ah", "uc1", 2, 4),
            ("db", "uc2", 0, 4), ("db", "uc2", 1, 3), ("db", "uc9", 2, 2), ("sk", "uc3", 0, 3), ("sk", "uc3", 1, 2), ("of", "uc7", 1, 2), ("of", "uc6", 2, 3)]
    for i, (res, case_id, week_offset, days) in enumerate(plan):
        entries.append(EffortEntry(id=f"plan{i}", resource_id=res, use_case_id=case_id, step="", week=this_monday + timedelta(weeks=week_offset), kind="Planned", days=days))
    db.add_all(entries)

    steerco_end = today - timedelta(days=15)
    db.add(Report(id="steerco-prev", name="SteerCo review", start=steerco_end - timedelta(days=14), end=steerco_end, status="SteerCo", kind="steerco", body="Previous SteerCo baseline.", refs=[]))
    note = "SAP BW access still pending from the source team."
    db.add(MeetingReview(id="mtg1", name="Weekly standup", source_text="CRM ingestion is blocked waiting for SAP access.", mode="Local rules", at=_ago(1), items=[
        {"id": new_id(), "use_case_id": "uc1", "use_case_name": "CRM document pipeline", "kind": "note", "title": "Progress note", "field": "note", "before": "", "after": note, "quote": "CRM ingestion is blocked waiting for SAP access.", "time": "", "op": {"op": "log_note", "use_case_id": "uc1", "text": note}, "decision": "Pending", "raw": {"use_case_id": "uc1", "kind": "note", "after": note, "quote": "CRM ingestion is blocked waiting for SAP access."}}]))
    for days, who, what, uc_id, path, before, after in [
        (21, "Ahmed Hassan", "Advanced CRM document pipeline: Design to Build", "uc1", "stage", "Design", "Build"),
        (9, "Sara Khan", "Advanced Standards document ingestion: Design to Build", "uc3", "stage", "Design", "Build"),
        (4, "local-manager", "Updated CRM document pipeline", "uc1", "health", "On track", "At risk"),
    ]:
        db.add(AuditLog(id=new_id(), at=_ago(days), who=who, what=what, use_case_ids=[uc_id], changes=[{"path": f"use_cases/{uc_id}/{path}", "before": before, "after": after}]))
    db.add(AuditLog(id=new_id(), at=_ago(3), who="local-manager", what="Demo workspace loaded", use_case_ids=[], changes=[]))
    db.commit()

    # Older snapshots give the trend lines something to show.
    base = build_metrics(db, today)
    older_cases = {k: v for k, v in base["cases"].items() if k not in ("uc8",)}
    for weeks_back in range(8, 0, -1):
        day = today - timedelta(weeks=weeks_back)
        m = dict(base)
        m["active"] = max(3, base["active"] - (1 if weeks_back > 4 else 0))
        m["at_risk"] = max(0, base["at_risk"] + (1 if weeks_back in (3, 4) else 0) - (1 if weeks_back > 5 else 0))
        eff = dict(base["effort"])
        eff["used"] = max(0, eff["used"] - weeks_back * 6)
        eff["balance"] = eff["budget"] - eff["used"]
        m["effort"] = eff
        m["cases"] = older_cases if weeks_back > 2 else base["cases"]
        if weeks_back >= 3:
            m["cases"] = {k: dict(v) for k, v in older_cases.items()}
            if "uc5" in m["cases"]:
                m["cases"]["uc5"]["stage"] = "Qualify"
            if "uc2" in m["cases"]:
                m["cases"]["uc2"]["stage"] = "Build"
        db.add(Snapshot(day=day, metrics=m))
    db.commit()
    record_snapshot(db, today)
    return True


DEMO_USE_CASE_IDS = frozenset(f"uc{i}" for i in range(1, 10))
DEMO_RESOURCE_IDS = frozenset({"ah", "db", "sk", "of"})


def is_demo_workspace(db: Session) -> bool:
    """True when the workspace still matches the sample pack (fixed use-case and team ids, nothing extra)."""
    uc_ids = {uc.id for uc in db.query(UseCase.id).all()}
    if not uc_ids or uc_ids != DEMO_USE_CASE_IDS:
        return False
    if {r.id for r in db.query(Resource).all()} != DEMO_RESOURCE_IDS:
        return False
    return db.query(UseCase).filter(UseCase.illustrative.is_(False)).count() == 0
