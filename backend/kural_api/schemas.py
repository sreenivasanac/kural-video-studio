"""Pydantic v2 request and response schemas for ``kural_api`` OpenAPI contract."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from kural_core.contracts import (
    EffectiveVideoConfig,
    ScriptView,
    TimestampGranularity,
    TranscriptSegmentContract,
)
from kural_pacing.planner import PacingEstimate

# ---------------------------------------------------------------------------
# Auth & Health
# ---------------------------------------------------------------------------


class LoginRequest(BaseModel):
    email: str
    password: str
    device_label: str | None = "web"


class UserResponse(BaseModel):
    id: str
    email: str
    display_name: str
    is_admin: bool
    has_rss_token: bool
    created_at: datetime


class LoginResponse(BaseModel):
    user: UserResponse
    expires_at: datetime


class CreateAPITokenRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["read", "pace", "ingest"])
    expires_in_days: int | None = Field(90, ge=1, le=365)

    @field_validator("scopes")
    @classmethod
    def validate_scopes(cls, value: list[str]) -> list[str]:
        allowed = {"read", "ingest", "pace", "voice", "admin"}
        cleaned = [s.strip() for s in value if s.strip()]
        if not cleaned:
            raise ValueError("scopes must include at least one scope.")
        invalid = sorted({s for s in cleaned if s not in allowed})
        if invalid:
            raise ValueError(
                f"Invalid scope(s): {', '.join(invalid)}. Allowed: {', '.join(sorted(allowed))}."
            )
        return list(dict.fromkeys(cleaned))


class APITokenResponse(BaseModel):
    id: str
    name: str
    prefix: str
    scopes: list[str]
    last_used_at: datetime | None = None
    expires_at: datetime | None = None
    revoked_at: datetime | None = None
    created_at: datetime


class CreatedAPITokenResponse(APITokenResponse):
    plaintext_token: str


class RotateRSSTokenResponse(BaseModel):
    rss_token: str
    feed_url: str


class PasskeyResponse(BaseModel):
    id: str
    credential_id: str
    label: str
    transports: list[str] = Field(default_factory=list)
    last_used_at: datetime | None = None
    created_at: datetime


class PasskeyRegisterOptionsRequest(BaseModel):
    label: str = Field(default="Passkey", max_length=120)


class PasskeyOptionsResponse(BaseModel):
    challenge_id: str
    public_key: dict[str, Any]


class PasskeyRegisterVerifyRequest(BaseModel):
    challenge_id: str = Field(..., min_length=1, max_length=64)
    label: str = Field(default="Passkey", max_length=120)
    credential: dict[str, Any]


class PasskeyLoginOptionsRequest(BaseModel):
    email: str | None = None


class PasskeyLoginVerifyRequest(BaseModel):
    challenge_id: str = Field(..., min_length=1, max_length=64)
    credential: dict[str, Any]
    device_label: str | None = "web-passkey"


class ToolProbeStatus(BaseModel):
    name: str
    available: bool
    detail: str | None = None


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    dev_mode: bool
    database: Literal["ok", "error"]
    online_daemons: int
    tools: list[ToolProbeStatus]


# ---------------------------------------------------------------------------
# Videos, Ingestion, Transcripts, Search, Summaries, Q&A
# ---------------------------------------------------------------------------


class VideoIngestRequest(BaseModel):
    url: str
    title: str | None = None
    channel_id: str | None = None
    channel_name: str | None = None
    duration_sec: int | None = Field(None, ge=0)
    thumbnail_url: str | None = None
    captions_raw: str | None = None
    captions_format: Literal["json3", "vtt"] = "json3"
    language_code: str | None = None
    segments: list[dict[str, Any]] | None = None
    timestamp_granularity: TimestampGranularity = "chunk"


class VideoIngestResponse(BaseModel):
    video_id: str
    source_platform: str
    source_id: str
    canonical_url: str
    status: str
    deduplicated: bool
    matched_preset_id: str | None = None
    transcript_id: str | None = None


class VideoSummaryItem(BaseModel):
    id: str
    source_platform: str
    source_id: str
    source_url: str
    title: str
    channel_id: str | None = None
    channel_name: str | None = None
    duration_sec: int | None = None
    thumbnail_url: str | None = None
    detected_langs: list[dict[str, Any]] | None = None
    matched_preset_id: str | None = None
    has_cached_audio: bool = False
    has_cached_video: bool = False
    status: str
    created_at: datetime
    updated_at: datetime


class VideoDetailResponse(VideoSummaryItem):
    overrides: dict[str, Any]
    effective_config: EffectiveVideoConfig
    active_transcript_id: str | None = None
    summary_count: int = 0


class VideoOverridesPatchRequest(BaseModel):
    overrides: dict[str, Any]
    quick_preset: dict[str, Any] | None = None


class TranscriptResponse(BaseModel):
    id: str
    video_id: str
    provider: str
    mode: str
    language_code: str | None = None
    keyterm_pack_id: str | None = None
    timestamp_granularity: TimestampGranularity
    diarized: bool
    is_active: bool
    cost_usd_micros: int
    segments: list[TranscriptSegmentContract]
    created_at: datetime


class TranscriptTransformRequest(BaseModel):
    target_script: Literal["native", "translit", "english"]
    start_ms: int | None = Field(None, ge=0)
    end_ms: int | None = Field(None, ge=0)


class ASRRunRequest(BaseModel):
    provider_chain: list[str] | None = None
    mode: Literal["codemix", "transcribe", "translate", "translit", "verbatim"] = "codemix"
    language_code: str = "unknown"
    keyterm_pack_id: str | None = None
    extra_keyterms: list[str] = Field(default_factory=list)
    diarize: bool = False


class ASRRunResponse(BaseModel):
    video_id: str
    transcript: TranscriptResponse
    cost_ledger_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class SearchHitResponse(BaseModel):
    segment_id: str
    transcript_id: str
    video_id: str
    video_title: str
    seq: int
    start_ms: int
    end_ms: int
    speaker: str | None = None
    text_codemix: str
    text_native: str | None = None
    text_translit: str | None = None
    text_english: str | None = None
    rank: float


class SearchResponse(BaseModel):
    query: str
    hits: list[SearchHitResponse]


class CreateSummaryRequest(BaseModel):
    prompt_template_id: str | None = None
    llm_provider: str | None = None
    llm_model: str | None = None
    transcript_id: str | None = None


class SummaryResponse(BaseModel):
    id: str
    video_id: str
    transcript_id: str
    prompt_template_id: str | None = None
    llm_provider: str
    llm_model: str
    content_md: str
    structured_json: dict[str, Any] | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd_micros: int
    latency_ms: int | None = None
    created_at: datetime


class QARequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    llm_provider: str | None = None
    transcript_id: str | None = None


class QAResponse(BaseModel):
    video_id: str
    transcript_id: str
    question: str
    answer_md: str
    llm_provider: str
    llm_model: str
    citations: list[dict[str, Any]] = Field(default_factory=list)
    cost_usd_micros: int = 0


# ---------------------------------------------------------------------------
# Layer 1/2/3 Config CRUD
# ---------------------------------------------------------------------------


class ChannelPresetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    match_rules_json: dict[str, Any] = Field(default_factory=dict)
    asr_provider_chain_json: list[str] = Field(
        default_factory=lambda: ["sarvam:saaras:v4", "captions"]
    )
    keyterm_pack_id: str | None = None
    prompt_template_id: str | None = None
    pacing_preset_json: dict[str, Any] = Field(default_factory=dict)
    auto_car_export: bool = False
    priority: int = 100


class ChannelPresetPatch(BaseModel):
    name: str | None = None
    match_rules_json: dict[str, Any] | None = None
    asr_provider_chain_json: list[str] | None = None
    keyterm_pack_id: str | None = None
    prompt_template_id: str | None = None
    pacing_preset_json: dict[str, Any] | None = None
    auto_car_export: bool | None = None
    priority: int | None = None


class ChannelPresetResponse(BaseModel):
    id: str
    name: str
    match_rules_json: dict[str, Any]
    asr_provider_chain_json: list[str]
    keyterm_pack_id: str | None = None
    prompt_template_id: str | None = None
    pacing_preset_json: dict[str, Any]
    auto_car_export: bool
    priority: int
    is_builtin: bool
    updated_at: datetime


class KeytermPackCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    language_tags_json: list[str] = Field(default_factory=list)
    terms_json: list[dict[str, Any]] = Field(default_factory=list)
    description: str | None = None


class KeytermPackPatch(BaseModel):
    name: str | None = None
    language_tags_json: list[str] | None = None
    terms_json: list[dict[str, Any]] | None = None
    description: str | None = None


class KeytermPackResponse(BaseModel):
    id: str
    name: str
    language_tags_json: list[str]
    terms_json: list[dict[str, Any]]
    description: str | None = None
    updated_at: datetime


class PromptTemplateCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    kind: Literal["summary", "chapters", "qa", "cleanup"] = "summary"
    system_prompt: str
    user_prompt_template: str
    output_schema_json: dict[str, Any] | None = None
    preferred_llm_json: dict[str, Any] | None = None
    is_default: bool = False


class PromptTemplatePatch(BaseModel):
    name: str | None = None
    kind: Literal["summary", "chapters", "qa", "cleanup"] | None = None
    system_prompt: str | None = None
    user_prompt_template: str | None = None
    output_schema_json: dict[str, Any] | None = None
    preferred_llm_json: dict[str, Any] | None = None
    is_default: bool | None = None


class PromptTemplateResponse(BaseModel):
    id: str
    name: str
    kind: str
    system_prompt: str
    user_prompt_template: str
    output_schema_json: dict[str, Any] | None = None
    preferred_llm_json: dict[str, Any] | None = None
    is_default: bool
    updated_at: datetime


class GlobalSettingsResponse(BaseModel):
    id: str
    settings: dict[str, Any]
    updated_at: datetime


class GlobalSettingsPatchRequest(BaseModel):
    settings: dict[str, Any]


class DeviceModulePrefUpdate(BaseModel):
    enabled_modules: dict[str, bool]
    default_tab: str = "read"
    compact_density: bool = False


class DeviceModulePrefResponse(BaseModel):
    id: str
    device_profile: Literal["extension_desktop", "web_desktop", "pwa_mobile"]
    enabled_modules: dict[str, bool]
    default_tab: str
    compact_density: bool
    updated_at: datetime


# ---------------------------------------------------------------------------
# Pacing, Render Jobs, Queues, Cost Ledger
# ---------------------------------------------------------------------------


class RenderJobCreateRequest(BaseModel):
    job_type: Literal["pace_mp4", "car_m4a", "rss_publish"] = "car_m4a"
    compute_target: Literal["local_daemon", "hetzner_cpu"] = "local_daemon"
    in_rss_feed: bool = False
    pacing_overrides: dict[str, Any] | None = None
    chapter_range_start_ms: int | None = None
    chapter_range_end_ms: int | None = None


class RenderJobResponse(BaseModel):
    id: str
    video_id: str
    transcript_id: str | None = None
    job_type: str
    compute_target: str
    params_json: dict[str, Any]
    status: str
    progress_pct: int
    output_path: str | None = None
    output_duration_sec: int | None = None
    output_bytes: int | None = None
    time_map_json: list[list[int]] | None = None
    in_rss_feed: bool
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class UnifiedJobStatusResponse(BaseModel):
    id: str
    kind: Literal["render", "voice"]
    video_id: str
    status: str
    progress_pct: int
    output_path: str | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class PacingEstimateRequest(BaseModel):
    pacing_overrides: dict[str, Any] | None = None


class PacingEstimateResponse(BaseModel):
    video_id: str
    estimate: PacingEstimate


class BatchQueueCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    source_type: Literal["playlist", "channel", "url_list"] = "url_list"
    source_url: str | None = None
    urls: list[str] = Field(default_factory=list)
    preset_id: str | None = None
    pipeline_stages: list[Literal["ingest", "asr", "summary", "car_m4a"]] = Field(
        default_factory=lambda: ["ingest", "asr", "summary"]
    )
    concurrency: int = Field(1, ge=1, le=4)
    max_item_cost_micros: int = Field(500_000, ge=0)
    max_total_cost_micros: int = Field(3_000_000, ge=0)


class BatchQueueItemResponse(BaseModel):
    id: str
    queue_id: str
    video_id: str | None = None
    source_url: str
    position: int
    status: str
    attempt_count: int
    next_retry_at: datetime | None = None
    estimated_cost_micros: int
    actual_cost_micros: int
    last_error: str | None = None


class BatchQueueResponse(BaseModel):
    id: str
    name: str
    source_type: str
    source_url: str | None = None
    preset_id: str | None = None
    pipeline_stages: list[str]
    status: str
    concurrency: int
    max_item_cost_micros: int
    max_total_cost_micros: int
    spent_cost_micros: int
    items: list[BatchQueueItemResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class CostSummaryResponse(BaseModel):
    daily_spent_micros: int
    daily_spent_usd: float
    monthly_spent_micros: int
    monthly_spent_usd: float
    total_spent_micros: int
    total_spent_usd: float
    by_category_micros: dict[str, int]
    by_provider_micros: dict[str, int]


class CostLedgerEntryResponse(BaseModel):
    id: str
    video_id: str | None = None
    batch_queue_id: str | None = None
    category: str
    provider: str
    units_consumed: float
    unit_type: str
    estimated_cost_micros: int
    actual_cost_micros: int
    is_preview: bool
    created_at: datetime


ScriptViewParam = ScriptView
