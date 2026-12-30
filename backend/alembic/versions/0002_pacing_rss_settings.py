"""pacing, car audio, podcast feed and per-channel settings

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

ADDED = {
    "user_settings": [
        sa.Column("pacing", sa.JSON()),
        sa.Column("prompts", sa.JSON()),
        sa.Column("limits", sa.JSON()),
        sa.Column("modules", sa.JSON()),
    ],
    "channel_presets": [
        sa.Column("name", sa.String(), nullable=False, server_default=""),
        sa.Column("pacing", sa.JSON()),
        sa.Column("focus", sa.String(), nullable=False, server_default=""),
        sa.Column("model_id", sa.String()),
        sa.Column("engine", sa.String()),
    ],
    "videos": [
        sa.Column("channel_handle", sa.String(), nullable=False, server_default=""),
        sa.Column("silence_map", sa.JSON()),
        sa.Column("overrides_json", sa.JSON(), nullable=False, server_default="{}"),
    ],
    "media_artifacts": [
        sa.Column("origin", sa.String(), nullable=False, server_default="fetched"),
        sa.Column("time_map_json", sa.JSON()),
        sa.Column("pacing_json", sa.JSON()),
        sa.Column("lufs", sa.Double()),
        sa.Column("true_peak_dbtp", sa.Double()),
        sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_accessed_at", sa.Integer(), nullable=False, server_default="0"),
    ],
    "jobs": [
        sa.Column("eta_sec", sa.Integer()),
        sa.Column("reserved_disk_bytes", sa.Integer(), nullable=False, server_default="0"),
    ],
}


def upgrade() -> None:
    for table, columns in ADDED.items():
        for column in columns:
            op.add_column(table, column)
    # A file someone attached to a YouTube or X link is an upload too. When a link has both, its
    # rows can't be told apart, so both are protected.
    op.execute(
        "UPDATE media_artifacts SET last_accessed_at = created_at, origin = CASE WHEN EXISTS ("
        "SELECT 1 FROM videos v WHERE v.id = media_artifacts.video_id AND v.platform = 'upload') "
        "OR EXISTS (SELECT 1 FROM upload_sessions u WHERE u.video_id = media_artifacts.video_id "
        "AND u.status = 'complete') THEN 'upload' ELSE 'fetched' END"
    )
    op.create_table(
        "rss_feeds",
        sa.Column("user_id", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.String(), nullable=False),
        sa.Column("key_version", sa.String(), nullable=False),
        sa.Column("nonce", sa.LargeBinary(), nullable=False),
        sa.Column("ciphertext", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.Integer(), nullable=False),
        sa.Column("rotated_at", sa.Integer()),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
        sa.UniqueConstraint("token_hash"),
    )


def downgrade() -> None:
    op.execute("DELETE FROM media_artifacts WHERE origin = 'rendered'")
    op.execute("DELETE FROM jobs WHERE kind IN ('pace_map', 'pace_mp4', 'car_m4a')")
    op.drop_table("rss_feeds")
    for table, columns in ADDED.items():
        for column in columns:
            op.drop_column(table, column.name)
