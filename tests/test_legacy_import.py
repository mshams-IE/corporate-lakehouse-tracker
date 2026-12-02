import json
from pathlib import Path

import pytest
from app.database import SessionLocal
from app.legacy_import import import_workspace
from app.models import UseCase


@pytest.fixture
def seed():
    return json.loads(Path("tests/fixtures/legacy_seed.json").read_text())


def test_import_legacy_seed(seed):
    from app.database import Base, engine
    from app.bootstrap import init_db

    Base.metadata.drop_all(bind=engine)
    init_db()
    db = SessionLocal()
    n = import_workspace(db, seed)
    assert n == 6
    assert db.query(UseCase).count() == 6
    uc = db.query(UseCase).filter(UseCase.id == "uc1").first()
    assert uc.stage in ("Design", "Build", "Discover", "Deploy", "Scope", "Qualify", "Live", "Intake")