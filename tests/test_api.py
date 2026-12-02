import json
from pathlib import Path

from app.models import UseCase


def test_state_and_portfolio(client):
    r = client.get("/api/state")
    assert r.status_code == 200
    assert r.json()["role"] == "Manager"
    r2 = client.get("/api/portfolio")
    assert r2.status_code == 200


def test_legacy_import_endpoint(client):
    seed = json.loads(Path("tests/fixtures/legacy_seed.json").read_text())
    r = client.post("/api/import/legacy", json={"workspace": seed})
    assert r.status_code == 200
    assert r.json()["imported"] == 6
    r2 = client.get("/api/today")
    assert r2.status_code == 200
    assert "alerts" in r2.json()


def test_replan(client):
    seed = json.loads(Path("tests/fixtures/legacy_seed.json").read_text())
    client.post("/api/import/legacy", json={"workspace": seed})
    body = {
        "entry_id": "uc1",
        "week": "2026-11-24",
    }
    # may fail without planned entries - test simulate path with explicit entries
    from app.database import SessionLocal
    from app.models import EffortEntry, Resource
    from datetime import date

    db = SessionLocal()
    ah = db.query(Resource).first()
    db.add(EffortEntry(id="plan1", resource_id=ah.id, use_case_id="uc1", week=date(2026, 12, 7), kind="Planned", days=3))
    db.commit()
    r = client.post("/api/replan/simulate", json={"entry_id": "plan1", "week": "2026-11-30"})
    assert r.status_code == 200
    assert "moves" in r.json()


def test_excel_export(client):
    seed = json.loads(Path("tests/fixtures/legacy_seed.json").read_text())
    client.post("/api/import/legacy", json={"workspace": seed})
    r = client.get("/api/export/excel")
    assert r.status_code == 200
    assert len(r.content) > 1000