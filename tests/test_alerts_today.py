from datetime import date, datetime, timedelta, timezone

from app.demo import load_demo
from app.models import ActionItem, AlertSnooze, AuditLog, Snapshot, UseCase
from app.services.alerts import compute_alerts

FROZEN = date(2030, 1, 15)
NOW = datetime(2030, 1, 15, 9, 0, tzinfo=timezone.utc)


def rules(alerts):
    return {a["rule"] for a in alerts}


def test_all_rules_fire_on_demo_data_with_frozen_date(db):
    load_demo(db, today=FROZEN)
    alerts = compute_alerts(db, FROZEN, NOW)
    assert {"stale_update", "target_overdue", "sla_breach", "missing_fields", "gate_ready", "dependency_owner", "dependency_aging", "overdue_actions", "capacity_over", "intake_triage", "pending_review"} <= rules(alerts)
    assert alerts == sorted(alerts, key=lambda a: -a["score"])
    for a in alerts:
        assert a["fix"]["type"]


def test_overdue_actions_are_grouped_by_owner(db):
    load_demo(db, today=FROZEN)
    alerts = [a for a in compute_alerts(db, FROZEN, NOW) if a["rule"] == "overdue_actions"]
    owners = [a.get("owner_id") for a in alerts]
    assert len(owners) == len(set(owners))


def test_snooze_hides_alert_until_expiry(db):
    load_demo(db, today=FROZEN)
    alert = compute_alerts(db, FROZEN, NOW)[0]
    db.add(AlertSnooze(alert_key=alert["key"], until=NOW + timedelta(days=2)))
    db.commit()
    assert alert["key"] not in {a["key"] for a in compute_alerts(db, FROZEN, NOW)}
    assert alert["key"] in {a["key"] for a in compute_alerts(db, FROZEN + timedelta(days=3), NOW + timedelta(days=3))}
    assert alert["key"] in {a["key"] for a in compute_alerts(db, FROZEN, NOW, include_snoozed=True)}


def test_target_date_alert_uses_threshold(db):
    load_demo(db, today=FROZEN)
    uc = db.query(UseCase).filter(UseCase.state == "Active", UseCase.stage == "Build").first()
    uc.target_date = FROZEN + timedelta(days=3)
    db.commit()
    mine = [a for a in compute_alerts(db, FROZEN, NOW) if a["use_case_id"] == uc.id and a["rule"].startswith("target")]
    assert mine and mine[0]["rule"] == "target_at_risk"
    uc.target_date = FROZEN + timedelta(days=30)
    db.commit()
    assert not [a for a in compute_alerts(db, FROZEN, NOW) if a["use_case_id"] == uc.id and a["rule"].startswith("target")]


def test_get_today_is_read_only(demo, db):
    before = (db.query(AuditLog).count(), db.query(Snapshot).count(), db.query(AlertSnooze).count())
    for _ in range(3):
        assert demo.get("/api/today").status_code == 200
    db.expire_all()
    assert before == (db.query(AuditLog).count(), db.query(Snapshot).count(), db.query(AlertSnooze).count())


def test_today_payload_has_all_blocks(demo):
    t = demo.get("/api/today").json()
    assert {"kpis", "trends", "alerts", "upcoming", "brief", "local_brief"} <= set(t)
    assert len(t["kpis"]["pipeline"]) >= 8
    assert t["local_brief"]["lines"]


def test_snooze_endpoint_then_alert_disappears(demo):
    alert = demo.get("/api/today").json()["alerts"][0]
    assert demo.post("/api/alerts/snooze", json={"key": alert["key"], "days": 3}).status_code == 200
    assert alert["key"] not in {a["key"] for a in demo.get("/api/today").json()["alerts"]}


def test_nudge_draft_without_ai_uses_template(demo):
    alerts = [a for a in demo.get("/api/today").json()["alerts"] if a["rule"] == "overdue_actions"]
    assert alerts
    r = demo.post("/api/today/nudge", json={"owner_id": alerts[0]["owner_id"]})
    assert r.status_code == 200 and r.json()["mode"] == "Template"


def test_ai_brief_requires_configuration(demo):
    r = demo.post("/api/today/brief")
    assert r.status_code == 400 and "CAII" in r.json()["detail"]


def test_snapshot_upsert_is_per_day(db):
    from app.services.metrics import record_snapshot

    load_demo(db, today=FROZEN)
    a = db.query(Snapshot).count()
    record_snapshot(db, FROZEN)
    record_snapshot(db, FROZEN)
    assert db.query(Snapshot).filter(Snapshot.day == FROZEN).count() == 1
    assert db.query(Snapshot).count() <= a + 1
