import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
DATA = ROOT / "data_test"
os.environ["TRACKER_DATA_DIR"] = str(DATA)
os.environ["TRACKER_DB_URL"] = f"sqlite:///{DATA / 'test.db'}"
os.environ["TRACKER_MANAGERS"] = "mgr"
os.environ.pop("TRACKER_DEV_MODE", None)
for key in ("CAII_BASE_URL", "CAII_MODEL", "CAII_EMBED_BASE_URL", "CAII_EMBED_MODEL", "CDP_TOKEN"):
    os.environ.pop(key, None)
os.environ["CAII_JWT_PATH"] = str(DATA / "no-jwt")

BASE_HEADERS = {"X-Tracker-Write": "1", "Origin": "http://testserver"}


def make_client(user: str = "mgr", perm: str | None = None, **extra) -> TestClient:
    from app.main import app

    headers = {**BASE_HEADERS, **extra}
    if user:
        headers["Remote-User"] = user
    if perm:
        headers["Remote-User-Perm"] = perm
    return TestClient(app, headers=headers)


@pytest.fixture()
def db_reset():
    from app.bootstrap import init_db
    from app.database import engine

    DATA.mkdir(parents=True, exist_ok=True)
    engine.dispose()
    for suffix in ("", "-wal", "-shm", "-journal"):
        (DATA / f"test.db{suffix}").unlink(missing_ok=True)
    init_db()
    yield
    engine.dispose()


@pytest.fixture()
def client(db_reset):
    with make_client() as c:
        yield c


@pytest.fixture()
def demo(client):
    r = client.post("/api/settings/demo")
    assert r.status_code == 200, r.text
    return client


@pytest.fixture()
def db(db_reset):
    from app.database import SessionLocal

    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture()
def as_user(db_reset):
    clients: list[TestClient] = []

    def factory(user: str, perm: str | None = None, **extra) -> TestClient:
        c = make_client(user, perm, **extra)
        c.__enter__()
        clients.append(c)
        return c

    yield factory
    for c in clients:
        c.__exit__(None, None, None)
