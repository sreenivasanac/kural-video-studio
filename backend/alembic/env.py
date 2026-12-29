"""Alembic environment: runs against the database Lucid is configured to use."""

from alembic import context
from lucid_core.db import get_engine
from lucid_core.models import Base


def include_object(_obj, name, type_, _reflected, _compare_to):  # noqa: ANN001, ANN201
    """transcript_fts and its shadow tables are an FTS5 index, not ORM tables."""
    return not (type_ == "table" and name.startswith("transcript_fts"))


with get_engine().connect() as connection:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        render_as_batch=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()
