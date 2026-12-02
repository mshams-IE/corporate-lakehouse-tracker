import sqlite3

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app.bootstrap import alembic_config, init_db
from app.database import Base, engine


def test_migrations_create_exactly_the_model_schema(db_reset):
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": True}), Base.metadata)
    assert diff == [], diff


def test_init_db_is_idempotent_and_versioned(db_reset):
    init_db()
    init_db()
    with engine.connect() as conn:
        assert conn.exec_driver_sql("select version_num from alembic_version").scalar() == "0002"
        assert conn.exec_driver_sql("select count(*) from lifecycle_stages").scalar() == 8
        assert conn.exec_driver_sql("select count(*) from workspace_meta").scalar() == 1


def test_downgrade_and_upgrade_round_trip(db_reset):
    engine.dispose()
    command.downgrade(alembic_config(), "base")
    command.upgrade(alembic_config(), "head")


def test_unversioned_database_is_copied_then_rebuilt(db_reset):
    from app.config import get_settings

    path = get_settings().tracker_data_dir / "test.db"
    engine.dispose()
    con = sqlite3.connect(path)
    con.execute("drop table alembic_version")
    con.commit()
    con.close()
    init_db()
    copies = list(path.parent.glob("test.pre-migration-*.db"))
    assert copies
    for c in copies:
        c.unlink()
