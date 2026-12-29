from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext

from lucid_core.db import get_engine, migrate
from lucid_core.models import Base


def test_migration_matches_the_models_and_runs_twice(settings):
    migrate()
    migrate()
    with get_engine().connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    assert [d for d in diff if "transcript_fts" not in str(d)] == []


def test_foreign_keys_and_wal_are_on(database):
    with get_engine().connect() as connection:
        assert connection.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert connection.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
