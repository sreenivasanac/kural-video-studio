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


def test_the_second_migration_tells_uploads_from_fetched_copies(settings):
    """An upload deleted to make room is gone for good, so older rows must be sorted correctly."""
    from alembic.config import Config

    from alembic import command
    from lucid_core.config import REPO_ROOT

    config = Config()
    config.set_main_option("script_location", str(REPO_ROOT / "backend/alembic"))
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(config, "0001")
    with get_engine().begin() as connection:
        run = connection.exec_driver_sql
        run("INSERT INTO users VALUES ('u', 'a@b.test', 'x', 1)")
        for video, platform in (("up", "upload"), ("attached", "youtube"), ("copy", "x")):
            run(
                "INSERT INTO videos (id, user_id, platform, source_id, title, channel, description,"
                " duration_sec, embeddable, indic_mode, indic_override, status, created_at)"
                f" VALUES ('{video}', 'u', '{platform}', '{video}', 't', '', '', 1, 1, 0, 0,"
                " 'ready', 1)"
            )
            run(
                "INSERT INTO media_artifacts VALUES "
                f"('{video}', 'u', '{video}', 'video', 'video/mp4', 'f', 'x', 1, 1, 77)"
            )
        run(
            "INSERT INTO upload_sessions VALUES "
            "('s', 'u', 'n', 'f', 1, 1, '[]', NULL, 'complete', 'attached', 1, 1)"
        )
    command.upgrade(config, "head")
    with get_engine().connect() as connection:
        rows = connection.exec_driver_sql(
            "SELECT id, origin, last_accessed_at, pinned FROM media_artifacts ORDER BY id"
        ).all()
    assert rows == [
        ("attached", "upload", 77, 0),
        ("copy", "fetched", 77, 0),
        ("up", "upload", 77, 0),
    ]
    command.downgrade(config, "0001")
    command.upgrade(config, "head")
