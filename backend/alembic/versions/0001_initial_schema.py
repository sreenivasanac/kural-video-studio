"""Initial Kural Video Studio schema (12 domain tables + system tables + FTS5).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-26
"""

from __future__ import annotations

from sqlalchemy import text

from alembic import op
from kural_core.db import FTS5_SETUP_STATEMENTS
from kural_core.models import Base

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    if bind.dialect.name == "sqlite":
        for stmt in FTS5_SETUP_STATEMENTS:
            bind.execute(text(stmt))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite":
        bind.execute(text("DROP TRIGGER IF EXISTS transcript_segments_au;"))
        bind.execute(text("DROP TRIGGER IF EXISTS transcript_segments_ad;"))
        bind.execute(text("DROP TRIGGER IF EXISTS transcript_segments_ai;"))
        bind.execute(text("DROP TABLE IF EXISTS transcript_segments_fts;"))
    Base.metadata.drop_all(bind=bind)
