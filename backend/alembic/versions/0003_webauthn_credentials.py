"""Add webauthn_credentials and webauthn_challenges tables for Passkey sign-in.

Revision ID: 0003_webauthn_credentials
Revises: 0002_daemon_pair_tokens
Create Date: 2026-12-27
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0003_webauthn_credentials"
down_revision = "0002_daemon_pair_tokens"
branch_labels = None
depends_on = None

JSONType = sa.JSON().with_variant(JSONB(), "postgresql")


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if not inspector.has_table("webauthn_credentials"):
        op.create_table(
            "webauthn_credentials",
            sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("credential_id", sa.String(length=512), nullable=False, unique=True),
            sa.Column("public_key", sa.Text(), nullable=False),
            sa.Column("sign_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("label", sa.String(length=120), nullable=False, server_default="Passkey"),
            sa.Column("transports_json", JSONType, nullable=False),
            sa.Column("aaguid", sa.String(length=64), nullable=True),
            sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_webauthn_credentials_user_id", "webauthn_credentials", ["user_id"])

    if not inspector.has_table("webauthn_challenges"):
        op.create_table(
            "webauthn_challenges",
            sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
            sa.Column(
                "user_id",
                sa.String(length=36),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=True,
            ),
            sa.Column("flow", sa.String(length=16), nullable=False),
            sa.Column("challenge_b64", sa.String(length=256), nullable=False, unique=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "flow IN ('register','authenticate')",
                name="ck_webauthn_challenges_flow",
            ),
        )
        op.create_index("ix_webauthn_challenges_expires_at", "webauthn_challenges", ["expires_at"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if inspector.has_table("webauthn_challenges"):
        op.drop_index("ix_webauthn_challenges_expires_at", table_name="webauthn_challenges")
        op.drop_table("webauthn_challenges")

    if inspector.has_table("webauthn_credentials"):
        op.drop_index("ix_webauthn_credentials_user_id", table_name="webauthn_credentials")
        op.drop_table("webauthn_credentials")
