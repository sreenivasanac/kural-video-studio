"""SQLAlchemy 2.0 ORM models for Kural Video Studio (SQLite WAL + Postgres portable)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from ulid import ULID

JSONType = JSON().with_variant(JSONB(), "postgresql")


def new_ulid() -> str:
    """Generate a lexicographically sortable 26-char ULID string."""
    return str(ULID())


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for all Kural Video Studio tables."""


# ---------------------------------------------------------------------------
# Supporting System Tables
# ---------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False, default="Owner")
    rss_token_hash: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    device_label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (Index("ix_sessions_user_id", "user_id"),)


class APIToken(Base):
    __tablename__ = "api_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    prefix: Mapped[str] = mapped_column(String(24), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    scopes_json: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (Index("ix_api_tokens_user_id", "user_id"),)


class PairedDaemon(Base):
    __tablename__ = "paired_daemons"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    tailscale_host: Mapped[str | None] = mapped_column(String(255), nullable=True)
    public_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    hmac_secret_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    capabilities_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class DaemonPairToken(Base):
    __tablename__ = "daemon_pair_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    redeemed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (Index("ix_daemon_pair_tokens_user_id", "user_id"),)


class WebAuthnCredential(Base):
    __tablename__ = "webauthn_credentials"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    credential_id: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    public_key: Mapped[str] = mapped_column(Text, nullable=False)
    sign_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    label: Mapped[str] = mapped_column(String(120), nullable=False, default="Passkey")
    transports_json: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    aaguid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (Index("ix_webauthn_credentials_user_id", "user_id"),)


class WebAuthnChallenge(Base):
    __tablename__ = "webauthn_challenges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    user_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True
    )
    flow: Mapped[str] = mapped_column(String(16), nullable=False)
    challenge_b64: Mapped[str] = mapped_column(String(256), nullable=False, unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (
        CheckConstraint("flow IN ('register','authenticate')", name="ck_webauthn_challenges_flow"),
        Index("ix_webauthn_challenges_expires_at", "expires_at"),
    )


class GlobalSettings(Base):
    __tablename__ = "global_settings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default="default")
    settings_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


# ---------------------------------------------------------------------------
# 12 Core Domain Tables (DESIGN_PLAN §2.2)
# ---------------------------------------------------------------------------


class KeytermPack(Base):
    __tablename__ = "keyterm_packs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    name: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    language_tags_json: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    terms_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, nullable=False, default=list)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class PromptTemplate(Base):
    __tablename__ = "prompt_templates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    name: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="summary")
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    user_prompt_template: Mapped[str] = mapped_column(Text, nullable=False)
    output_schema_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    preferred_llm_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    __table_args__ = (
        CheckConstraint("kind IN ('summary','chapters','qa','cleanup')", name="ck_prompt_templates_kind"),
    )


class ChannelPreset(Base):
    __tablename__ = "channel_presets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    name: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    match_rules_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    asr_provider_chain_json: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    keyterm_pack_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("keyterm_packs.id", ondelete="SET NULL"), nullable=True
    )
    prompt_template_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("prompt_templates.id", ondelete="SET NULL"), nullable=True
    )
    pacing_preset_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    auto_car_export: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    is_builtin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    __table_args__ = (Index("ix_channel_presets_priority", "priority"),)


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    source_platform: Mapped[str] = mapped_column(String(16), nullable=False)
    source_id: Mapped[str] = mapped_column(String(128), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    channel_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    channel_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    duration_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)
    thumbnail_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    detected_langs_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONType, nullable=True)
    media_cache_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    matched_preset_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("channel_presets.id", ondelete="SET NULL"), nullable=True
    )
    overrides_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    transcripts: Mapped[list[Transcript]] = relationship(
        back_populates="video", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint("source_platform IN ('youtube','x','upload')", name="ck_videos_source_platform"),
        UniqueConstraint("source_platform", "source_id", name="uq_videos_platform_source_id"),
        Index("ix_videos_channel_id", "channel_id"),
        Index("ix_videos_created_at", "created_at"),
    )


class Transcript(Base):
    __tablename__ = "transcripts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    video_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    mode: Mapped[str] = mapped_column(String(32), nullable=False, default="codemix")
    language_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    keyterm_pack_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("keyterm_packs.id", ondelete="SET NULL"), nullable=True
    )
    timestamp_granularity: Mapped[str] = mapped_column(String(32), nullable=False, default="chunk")
    diarized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    cost_usd_micros: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    video: Mapped[Video] = relationship(back_populates="transcripts")
    segments: Mapped[list[TranscriptSegment]] = relationship(
        back_populates="transcript", cascade="all, delete-orphan", order_by="TranscriptSegment.seq"
    )

    __table_args__ = (
        CheckConstraint(
            "timestamp_granularity IN ('word','chunk','interpolated')",
            name="ck_transcripts_timestamp_granularity",
        ),
        Index("ix_transcripts_video_active", "video_id", "is_active"),
        Index("ix_transcripts_provider", "provider"),
    )


class TranscriptSegment(Base):
    __tablename__ = "transcript_segments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    transcript_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    start_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    end_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    speaker: Mapped[str | None] = mapped_column(String(120), nullable=True)
    text_codemix: Mapped[str] = mapped_column(Text, nullable=False)
    text_native: Mapped[str | None] = mapped_column(Text, nullable=True)
    text_translit: Mapped[str | None] = mapped_column(Text, nullable=True)
    text_english: Mapped[str | None] = mapped_column(Text, nullable=True)
    words_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONType, nullable=True)
    avg_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)

    transcript: Mapped[Transcript] = relationship(back_populates="segments")

    __table_args__ = (
        CheckConstraint("end_ms >= start_ms", name="ck_transcript_segments_end_ge_start"),
        UniqueConstraint("transcript_id", "seq", name="uq_transcript_segments_seq"),
        Index("ix_transcript_segments_start_ms", "transcript_id", "start_ms"),
    )


class Summary(Base):
    __tablename__ = "summaries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    video_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    transcript_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("transcripts.id", ondelete="CASCADE"), nullable=False
    )
    prompt_template_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("prompt_templates.id", ondelete="SET NULL"), nullable=True
    )
    llm_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    llm_model: Mapped[str] = mapped_column(String(128), nullable=False)
    content_md: Mapped[str] = mapped_column(Text, nullable=False)
    structured_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_usd_micros: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (
        Index("ix_summaries_video_created", "video_id", "created_at"),
        Index("ix_summaries_transcript_id", "transcript_id"),
    )


class RenderJob(Base):
    __tablename__ = "render_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    video_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    transcript_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("transcripts.id", ondelete="SET NULL"), nullable=True
    )
    job_type: Mapped[str] = mapped_column(String(32), nullable=False)
    compute_target: Mapped[str] = mapped_column(String(32), nullable=False, default="local_daemon")
    params_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    progress_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    output_duration_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    time_map_json: Mapped[list[list[int]] | None] = mapped_column(JSONType, nullable=True)
    in_rss_feed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint("job_type IN ('pace_mp4','car_m4a','rss_publish')", name="ck_render_jobs_type"),
        CheckConstraint(
            "compute_target IN ('local_daemon','hetzner_cpu')", name="ck_render_jobs_compute_target"
        ),
        Index("ix_render_jobs_video_created", "video_id", "created_at"),
        Index("ix_render_jobs_status", "status"),
        Index("ix_render_jobs_rss", "in_rss_feed", "completed_at"),
    )


class VoiceJob(Base):
    __tablename__ = "voice_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    video_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("videos.id", ondelete="CASCADE"), nullable=False
    )
    transcript_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("transcripts.id", ondelete="SET NULL"), nullable=True
    )
    audio_provider: Mapped[str] = mapped_column(String(64), nullable=False)
    lipsync_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    range_start_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    range_end_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="preview_running")
    preview_start_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    preview_duration_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    preview_asset_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    estimated_cost_micros: Mapped[int] = mapped_column(BigInteger, nullable=False)
    confirmation_token_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    confirmation_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actual_cost_micros: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    output_asset_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        # Hard DB-level enforcement: cannot execute full voice/GPU job without preview & confirmation.
        CheckConstraint(
            "status NOT IN ('confirmed_queued','running','completed') "
            "OR (preview_asset_path IS NOT NULL AND confirmed_at IS NOT NULL)",
            name="ck_voice_jobs_preview_and_confirmed",
        ),
        Index("ix_voice_jobs_video_created", "video_id", "created_at"),
        Index("ix_voice_jobs_status", "status"),
    )


class BatchQueue(Base):
    __tablename__ = "batch_queues"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    preset_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("channel_presets.id", ondelete="SET NULL"), nullable=True
    )
    pipeline_stages_json: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    concurrency: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    max_item_cost_micros: Mapped[int] = mapped_column(BigInteger, nullable=False, default=500_000)
    max_total_cost_micros: Mapped[int] = mapped_column(BigInteger, nullable=False, default=3_000_000)
    spent_cost_micros: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    items: Mapped[list[BatchQueueItem]] = relationship(
        back_populates="queue", cascade="all, delete-orphan", order_by="BatchQueueItem.position"
    )

    __table_args__ = (
        CheckConstraint("source_type IN ('playlist','channel','url_list')", name="ck_batch_queues_source_type"),
        Index("ix_batch_queues_status", "status"),
    )


class BatchQueueItem(Base):
    __tablename__ = "batch_queue_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    queue_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("batch_queues.id", ondelete="CASCADE"), nullable=False
    )
    video_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("videos.id", ondelete="SET NULL"), nullable=True
    )
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    estimated_cost_micros: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    actual_cost_micros: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    queue: Mapped[BatchQueue] = relationship(back_populates="items")

    __table_args__ = (
        UniqueConstraint("queue_id", "position", name="uq_batch_queue_items_pos"),
        Index("ix_batch_queue_items_status_retry", "status", "next_retry_at"),
    )


class CostLedger(Base):
    __tablename__ = "cost_ledger"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    video_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("videos.id", ondelete="SET NULL"), nullable=True
    )
    batch_queue_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("batch_queues.id", ondelete="SET NULL"), nullable=True
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    units_consumed: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    unit_type: Mapped[str] = mapped_column(String(32), nullable=False)
    estimated_cost_micros: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    actual_cost_micros: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    is_preview: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (
        CheckConstraint(
            "category IN ('ingest','asr','llm','voice_audio','voice_lipsync','gpu')",
            name="ck_cost_ledger_category",
        ),
        Index("ix_cost_ledger_created_at", "created_at"),
        Index("ix_cost_ledger_category_created", "category", "created_at"),
        Index("ix_cost_ledger_video_id", "video_id"),
        Index("ix_cost_ledger_batch_queue_id", "batch_queue_id"),
    )


class DeviceModulePref(Base):
    __tablename__ = "device_module_prefs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_ulid)
    device_profile: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    enabled_modules_json: Mapped[dict[str, bool]] = mapped_column(JSONType, nullable=False, default=dict)
    default_tab: Mapped[str] = mapped_column(String(32), nullable=False, default="read")
    compact_density: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    __table_args__ = (
        CheckConstraint(
            "device_profile IN ('extension_desktop','web_desktop','pwa_mobile')",
            name="ck_device_module_prefs_profile",
        ),
    )
