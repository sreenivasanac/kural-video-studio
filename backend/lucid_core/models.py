"""Database tables. Times are integer Unix seconds (UTC); money is integer micro-USD."""

from __future__ import annotations

import time
import uuid
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

ACTIVE = ("queued", "running")  # job statuses with work still to do


def new_id() -> str:
    return uuid.uuid4().hex


def now() -> int:
    return int(time.time())


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON}


def _pk() -> Mapped[str]:
    return mapped_column(String(32), primary_key=True, default=new_id)


def _user() -> Mapped[str]:
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


def _video() -> Mapped[str]:
    return mapped_column(ForeignKey("videos.id", ondelete="CASCADE"), index=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = _pk()
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    created_at: Mapped[int] = mapped_column(default=now)


class LoginSession(Base):
    __tablename__ = "sessions"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _user()
    token_hash: Mapped[str] = mapped_column(unique=True)
    csrf_token_hash: Mapped[str]
    created_at: Mapped[int] = mapped_column(default=now)
    expires_at: Mapped[int]


class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(index=True)
    at: Mapped[int]


class Passkey(Base):
    __tablename__ = "passkeys"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _user()
    credential_id: Mapped[str] = mapped_column(unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int]
    label: Mapped[str]
    created_at: Mapped[int] = mapped_column(default=now)
    last_used_at: Mapped[int | None]


class PasskeyChallenge(Base):
    __tablename__ = "passkey_challenges"
    id: Mapped[str] = _pk()
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    flow: Mapped[str]  # register | login
    challenge: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[int]
    consumed_at: Mapped[int | None]


class ApiToken(Base):
    __tablename__ = "api_tokens"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _user()
    name: Mapped[str]
    prefix: Mapped[str]
    token_hash: Mapped[str] = mapped_column(unique=True)
    scopes: Mapped[list[Any]]
    created_at: Mapped[int] = mapped_column(default=now)
    expires_at: Mapped[int]
    revoked_at: Mapped[int | None]
    last_used_at: Mapped[int | None]


class ProviderCredential(Base):
    __tablename__ = "provider_credentials"
    __table_args__ = (UniqueConstraint("user_id", "provider"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _user()
    provider: Mapped[str]
    key_version: Mapped[str]
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    key_hint: Mapped[str]
    updated_at: Mapped[int] = mapped_column(default=now, onupdate=now)


class UserSettings(Base):
    __tablename__ = "user_settings"
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    default_model: Mapped[str | None]
    ollama_url: Mapped[str | None]
    voice_provider: Mapped[str | None]
    pacing: Mapped[dict[str, Any] | None]
    prompts: Mapped[dict[str, Any] | None]  # {"summary": "...", "insights": "...", "comments": "..."}
    limits: Mapped[dict[str, Any] | None]  # spending limits in micro-USD, see budget.Limits
    modules: Mapped[dict[str, Any] | None]  # which parts of the app show: {"car": false}


class ChannelPreset(Base):
    __tablename__ = "channel_presets"
    __table_args__ = (UniqueConstraint("user_id", "channel"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _user()
    channel: Mapped[str]  # a channel's name or @handle; * stands for anything
    native_lang: Mapped[str | None]
    keyterms: Mapped[list[Any]] = mapped_column(default=list)
    name: Mapped[str] = mapped_column(default="")
    pacing: Mapped[dict[str, Any] | None]  # only what differs from the person's defaults
    focus: Mapped[str] = mapped_column(default="")
    model_id: Mapped[str | None]
    engine: Mapped[str | None]


class Video(Base):
    __tablename__ = "videos"
    __table_args__ = (UniqueConstraint("user_id", "platform", "source_id"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _user()
    platform: Mapped[str]  # youtube | x | upload
    source_id: Mapped[str]
    source_url: Mapped[str | None]
    title: Mapped[str]
    channel: Mapped[str] = mapped_column(default="")
    channel_handle: Mapped[str] = mapped_column(default="")  # @name
    description: Mapped[str] = mapped_column(default="")
    duration_sec: Mapped[int] = mapped_column(default=0)
    embeddable: Mapped[bool] = mapped_column(default=True)
    # YouTube API data must be refreshed or removed within 30 days (Developer Policies III.E.4).
    metadata_expires_at: Mapped[int | None] = mapped_column(index=True)
    indic_mode: Mapped[bool] = mapped_column(default=False)
    native_lang: Mapped[str | None]  # ta | hi | sa
    indic_override: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(default="queued")  # queued | working | ready | failed
    error_code: Mapped[str | None]
    error_message: Mapped[str | None]
    waveform: Mapped[dict[str, Any] | None]
    silence_map: Mapped[dict[str, Any] | None]  # pauses and music in the sound, see lucid_pacing.vad
    # Pacing and focus set for this video only.
    overrides_json: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[int] = mapped_column(default=now)


class UploadSession(Base):
    __tablename__ = "upload_sessions"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _user()
    original_name: Mapped[str]
    server_filename: Mapped[str]
    chunk_size_bytes: Mapped[int]
    expected_size: Mapped[int]
    received_chunks: Mapped[list[Any]] = mapped_column(default=list)
    sha256: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="open")  # open | completing | complete
    video_id: Mapped[str | None]
    created_at: Mapped[int] = mapped_column(default=now)
    expires_at: Mapped[int] = mapped_column(index=True)


class Transcript(Base):
    __tablename__ = "transcripts"
    video_id: Mapped[str] = mapped_column(
        ForeignKey("videos.id", ondelete="CASCADE"), primary_key=True
    )
    job_id: Mapped[str]  # the job that made it, so a restarted job knows this step is done
    engine: Mapped[str]  # sarvam | gemini-url | gemini-audio | captions
    language_code: Mapped[str | None]
    timestamps_approx: Mapped[bool] = mapped_column(default=False)
    # [{"start": 12.4, "end": 31.0}, ...]; scripts hold one text per segment, in order.
    segments: Mapped[list[Any]]
    scripts: Mapped[dict[str, Any]]
    words: Mapped[list[Any] | None]
    created_at: Mapped[int] = mapped_column(default=now)


class Analysis(Base):
    __tablename__ = "analyses"
    __table_args__ = (UniqueConstraint("video_id", "kind", "variant", "model_id"),)
    id: Mapped[str] = _pk()
    video_id: Mapped[str] = _video()
    kind: Mapped[str]  # insights | summary | comments
    # insights: the style plus a hash of any custom focus; comments: hash of the comments used.
    variant: Mapped[str] = mapped_column(default="")
    model_id: Mapped[str]
    payload: Mapped[dict[str, Any]]
    cost_micro_usd: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[int] = mapped_column(default=now)


class CommentsCache(Base):
    __tablename__ = "comments_cache"
    source_id: Mapped[str] = mapped_column(primary_key=True)  # YouTube video ID
    comments: Mapped[list[Any]]
    disabled: Mapped[bool] = mapped_column(default=False)
    tldr: Mapped[str | None]  # for the homepage; a user's own TLDR is an Analysis
    fetched_at: Mapped[int] = mapped_column(default=now)
    expires_at: Mapped[int] = mapped_column(index=True)


class MediaArtifact(Base):
    __tablename__ = "media_artifacts"
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _user()
    video_id: Mapped[str] = _video()
    kind: Mapped[str]  # video | audio (the talk itself), paced_mp4 | car_m4a (made from it)
    origin: Mapped[str]  # upload | fetched | rendered; uploads are never deleted to make room
    mime_type: Mapped[str]
    file_path: Mapped[str]  # relative to the media directory
    sha256: Mapped[str]
    size_bytes: Mapped[int]
    duration_ms: Mapped[int]
    # Rendered files only: where each moment went, the settings used, and the measured loudness.
    time_map_json: Mapped[dict[str, Any] | None]
    pacing_json: Mapped[dict[str, Any] | None]
    lufs: Mapped[float | None]
    true_peak_dbtp: Mapped[float | None]
    pinned: Mapped[bool] = mapped_column(default=False)  # kept, and in the podcast feed
    created_at: Mapped[int] = mapped_column(default=now)
    last_accessed_at: Mapped[int] = mapped_column(default=now)


class RssFeed(Base):
    __tablename__ = "rss_feeds"
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    token_hash: Mapped[str] = mapped_column(unique=True)  # finds the feed
    key_version: Mapped[str]  # the rest shows the owner their link again
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[int] = mapped_column(default=now)
    rotated_at: Mapped[int | None]


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("ix_jobs_claim", "status", "lease_expires_at"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = _user()
    video_id: Mapped[str] = _video()
    kind: Mapped[str]  # ingest | transcribe | pace_map | pace_mp4 | car_m4a
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    status: Mapped[str] = mapped_column(default="queued")
    # queued | running | done | failed | cancelled
    progress_pct: Mapped[int] = mapped_column(default=0)
    stage_label: Mapped[str] = mapped_column(default="Waiting to start")
    eta_sec: Mapped[int | None]
    # While waiting or running: room for everything it writes, and the part of it that stays.
    reserved_disk_bytes: Mapped[int] = mapped_column(default=0)
    reserved_keep_bytes: Mapped[int] = mapped_column(default=0)
    claimed_by: Mapped[str | None]
    lease_expires_at: Mapped[int | None]
    attempt: Mapped[int] = mapped_column(default=0)
    # Sarvam Batch job, kept so a restart polls the paid job instead of submitting another.
    provider_job_id: Mapped[str | None]
    provider_state: Mapped[dict[str, Any] | None]
    estimated_micro_usd: Mapped[int] = mapped_column(default=0)
    actual_micro_usd: Mapped[int] = mapped_column(default=0)
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    error_code: Mapped[str | None]
    error_message: Mapped[str | None]
    created_at: Mapped[int] = mapped_column(default=now)
    updated_at: Mapped[int] = mapped_column(default=now, onupdate=now)


class JobEvent(Base):
    __tablename__ = "job_events"
    __table_args__ = (Index("ix_job_events_user", "user_id", "id"), {"sqlite_autoincrement": True})
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"))
    payload: Mapped[dict[str, Any]]
    created_at: Mapped[int] = mapped_column(default=now)


class UsageLedger(Base):
    __tablename__ = "usage_ledger"
    __table_args__ = (Index("ix_usage_month", "user_id", "month_ym"),)
    id: Mapped[str] = _pk()
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    job_id: Mapped[str | None] = mapped_column(index=True)
    endpoint: Mapped[str]
    provider: Mapped[str]
    status: Mapped[str] = mapped_column(default="reserved")  # reserved | settled | released
    estimated_micro_usd: Mapped[int]
    actual_micro_usd: Mapped[int] = mapped_column(default=0)
    month_ym: Mapped[str]
    created_at: Mapped[int] = mapped_column(default=now)


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeat"
    worker_id: Mapped[str] = mapped_column(primary_key=True)
    at: Mapped[int]
