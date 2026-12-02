import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ["TRACKER_DATA_DIR"] = str(ROOT / "data_test")
os.environ["TRACKER_DB_URL"] = f"sqlite:///{ROOT / 'data_test' / 'test.db'}"
os.environ["TRACKER_SKIP_DEMO"] = "1"


@pytest.fixture()
def client():
    from app.bootstrap import init_db
    from app.database import Base, engine, SessionLocal
    from app.main import app

    if (ROOT / "data_test").exists():
        pass
    (ROOT / "data_test").mkdir(parents=True, exist_ok=True)
    Base.metadata.drop_all(bind=engine)
    init_db()
    with TestClient(app) as c:
        yield c
    db = SessionLocal()
    db.close()