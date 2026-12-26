"""Add daemon_pair_tokens table for persistent one-time Mac daemon pairing.

Revision ID: 0002_daemon_pair_tokens
Revises: 0001_initial_schema
Create Date: 2026-12-26
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0002_daemon_pair_tokens"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("daemon_pair_tokens"):
        return
    op.create_table(
        "daemon_pair_tokens",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(length=128), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("redeemed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_daemon_pair_tokens_user_id", "daemon_pair_tokens", ["user_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("daemon_pair_tokens"):
        return
    op.drop_index("ix_daemon_pair_tokens_user_id", table_name="daemon_pair_tokens")
    op.drop_table("daemon_pair_tokens")
