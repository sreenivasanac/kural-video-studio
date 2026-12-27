"""Shared port and data contracts for Kural Video Studio.

This module is the ONLY module from ``kural_core`` that ``kural_voice`` is
permitted to import. It must stay free of SQLAlchemy, database, pacing, and
FastAPI API internals so ``kural_voice`` can split into a standalone service
with zero rewrite.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

MICRODOLLARS_PER_USD: int = 1_000_000


def usd_to_micros(usd: float) -> int:
    """Convert USD float to integer microdollars (1 USD = 1_000_000 micros)."""
    return int(round(usd * MICRODOLLARS_PER_USD))


def micros_to_usd(micros: int) -> float:
    """Convert integer microdollars to USD float."""
    return round(micros / MICRODOLLARS_PER_USD, 6)


# ---------------------------------------------------------------------------
# Media, Transcript & Cost Contracts
# ---------------------------------------------------------------------------


TimestampGranularity = Literal["word", "chunk", "interpolated"]
ASRMode = Literal["codemix", "transcribe", "translate", "translit", "verbatim"]
ScriptView = Literal["codemix", "native", "translit", "english"]
CostCategory = Literal["ingest", "asr", "llm", "voice_audio", "voice_lipsync", "gpu"]
VoiceJobStatus = Literal[
    "preview_running",
    "awaiting_confirmation",
    "confirmed_queued",
    "running",
    "completed",
    "failed",
    "cancelled",
]


class MediaRef(BaseModel):
    """Canonical reference to a cached audio/video media artifact."""

    video_id: str
    local_path: str | None = None
    remote_url: str | None = None
    mime_type: str = "audio/mp4"
    duration_sec: int = Field(0, ge=0)
    byte_size: int | None = None
    sha256: str | None = None
    cache_host: Literal["daemon", "server", "remote"] = "server"


class WordTiming(BaseModel):
    """Word-level timestamp span inside a transcript segment."""

    w: str
    s: int = Field(..., ge=0, description="Start time in milliseconds")
    e: int = Field(..., ge=0, description="End time in milliseconds")
    c: float | None = Field(None, ge=0.0, le=1.0, description="Confidence 0..1")


class TranscriptSegmentContract(BaseModel):
    """Port-level transcript utterance with optional multi-script text and word timings."""

    id: str | None = None
    seq: int = Field(..., ge=0)
    start_ms: int = Field(..., ge=0)
    end_ms: int = Field(..., ge=0)
    speaker: str | None = None
    text_codemix: str
    text_native: str | None = None
    text_translit: str | None = None
    text_english: str | None = None
    words: list[WordTiming] | None = None
    avg_confidence: float | None = Field(None, ge=0.0, le=1.0)


class TranscriptContract(BaseModel):
    """Port-level transcript payload shared across Read, Pace, and Voice."""

    id: str
    video_id: str
    provider: str
    mode: ASRMode = "codemix"
    language_code: str | None = None
    timestamp_granularity: TimestampGranularity = "chunk"
    diarized: bool = False
    segments: list[TranscriptSegmentContract] = Field(default_factory=list)


class CostEstimate(BaseModel):
    """Upper-bound pre-execution cost estimate in integer microdollars."""

    category: CostCategory
    provider: str
    units_estimated: float = Field(..., ge=0.0)
    unit_type: Literal["audio_sec", "tokens", "credits", "gpu_sec"]
    estimated_cost_micros: int = Field(..., ge=0)
    is_preview: bool = False
    breakdown: dict[str, Any] = Field(default_factory=dict)

    @property
    def estimated_cost_usd(self) -> float:
        return micros_to_usd(self.estimated_cost_micros)


class VoiceJobRecord(BaseModel):
    """Transport DTO for voice jobs across the kural_voice port boundary."""

    id: str
    video_id: str
    transcript_id: str | None = None
    audio_provider: str
    lipsync_provider: str | None = None
    range_start_ms: int = Field(0, ge=0)
    range_end_ms: int = Field(..., gt=0)
    params_json: dict[str, Any] = Field(default_factory=dict)
    status: VoiceJobStatus
    preview_start_ms: int = Field(0, ge=0)
    preview_duration_sec: int = Field(30, ge=5, le=60)
    preview_asset_path: str | None = None
    estimated_cost_micros: int = Field(..., ge=0)
    confirmation_token_hash: str | None = None
    confirmation_expires_at: datetime | None = None
    confirmed_at: datetime | None = None
    actual_cost_micros: int = Field(0, ge=0)
    output_asset_path: str | None = None
    error_message: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


# ---------------------------------------------------------------------------
# Port Protocols (Dependency Inversion for Zero-Rewrite kural_voice Split)
# ---------------------------------------------------------------------------


@runtime_checkable
class CostLedgerPort(Protocol):
    """Port for checking budget caps and recording spend entries."""

    async def check_budget(
        self,
        estimated_cost_micros: int,
        *,
        video_id: str | None = None,
        is_preview: bool = False,
    ) -> tuple[bool, str | None]:
        """Return ``(allowed, reason_if_denied)``."""
        ...

    async def record_entry(
        self,
        *,
        video_id: str | None,
        category: CostCategory,
        provider: str,
        units_consumed: float,
        unit_type: Literal["audio_sec", "tokens", "credits", "gpu_sec"],
        estimated_cost_micros: int,
        actual_cost_micros: int,
        is_preview: bool = False,
    ) -> str:
        """Persist a ledger row and return its ID."""
        ...

    async def reserve_entry(
        self,
        *,
        video_id: str | None,
        category: CostCategory,
        provider: str,
        units_estimated: float,
        unit_type: Literal["audio_sec", "tokens", "credits", "gpu_sec"],
        estimated_cost_micros: int,
        is_preview: bool = False,
    ) -> tuple[bool, str | None, str | None]:
        """Atomically check budget caps and reserve spend.

        Returns ``(allowed, ledger_entry_id, reason_if_denied)``.
        """
        ...

    async def reconcile_entry(
        self,
        entry_id: str,
        *,
        actual_cost_micros: int,
        units_consumed: float | None = None,
    ) -> None:
        """Replace a reserved entry's estimate with reconciled actual cost."""
        ...


@runtime_checkable
class StoragePort(Protocol):
    """Port for accessing media/transcript inputs and storing generated assets."""

    async def get_media_ref(self, video_id: str) -> MediaRef | None:
        ...

    async def get_transcript(self, video_id: str) -> TranscriptContract | None:
        ...

    async def save_asset(self, relative_path: str, content: bytes) -> str:
        """Persist bytes at relative_path and return the stored relative path."""
        ...

    async def asset_exists(self, relative_path: str) -> bool:
        ...

    async def read_asset(self, relative_path: str) -> bytes | None:
        """Read bytes stored at relative_path, or None if missing / invalid."""
        ...


@runtime_checkable
class JobStatusPort(Protocol):
    """Port for persisting and updating voice_jobs records."""

    async def create_voice_job(self, job: VoiceJobRecord) -> VoiceJobRecord:
        ...

    async def get_voice_job(self, job_id: str) -> VoiceJobRecord | None:
        ...

    async def list_voice_jobs(self, video_id: str | None = None) -> list[VoiceJobRecord]:
        ...

    async def update_voice_job(self, job: VoiceJobRecord) -> VoiceJobRecord:
        ...

    async def compare_and_swap_voice_job(
        self, expected_status: VoiceJobStatus, job: VoiceJobRecord
    ) -> bool:
        """Atomically update ``job`` only if its stored status equals ``expected_status``."""
        ...


@dataclass(slots=True)
class VoiceServiceDeps:
    """Dependency container injected into ``kural_voice.create_voice_router``."""

    cost_ledger: CostLedgerPort
    storage: StoragePort
    jobs: JobStatusPort
    secret_key: str = "kural-dev-voice-secret"
    confirmation_ttl_minutes: int = 15
    provider_keys: dict[str, str] = field(default_factory=dict)
    auto_execute_confirmed: bool = False
    http_client: Any | None = None


# ---------------------------------------------------------------------------
# 3-Layer Configurability Pydantic v2 Schema (DESIGN_PLAN §9.2)
# ---------------------------------------------------------------------------


class PacingConfig(BaseModel):
    """Feature 4: Fine-grained pacing sliders & presets."""

    base_speed: float = Field(1.20, ge=0.75, le=2.00)
    pause_floor_ms: int = Field(220, ge=150, le=500)  # Never 0 ms; preserves natural breaths
    breath_pad_ms: int = Field(80, ge=30, le=200)
    silence_speed: float = Field(2.60, ge=1.25, le=4.00)
    vad_threshold: float = Field(0.50, ge=0.20, le=0.85)
    filler_trim_enabled: bool = False  # Requires word timestamps + opt-in
    adaptive_curve_enabled: bool = True  # Tier C syllable-rate equalization
    target_syllables_per_sec: float = Field(5.2, ge=3.5, le=7.0)
    adaptive_min_speed: float = Field(0.95, ge=0.80, le=1.20)
    adaptive_max_speed: float = Field(1.65, ge=1.20, le=2.20)
    stretch_engine: Literal["sonic", "signalsmith"] = "sonic"


class CarExportConfig(BaseModel):
    """Feature 5: Car / audio-only fast export (M4A + private podcast RSS)."""

    enabled: bool = True
    audio_bitrate_kbps: Literal[64, 96, 128, 192] = 128
    target_lufs: float = Field(-16.0, ge=-20.0, le=-12.0)
    embed_chapters: bool = True
    auto_publish_to_rss: bool = True


class ComputeAndBudgetConfig(BaseModel):
    """Feature 6: Per-job cost cap & auto compute router."""

    compute_policy: Literal["auto", "local_only", "cloud_only"] = "auto"
    allow_supadata_fallback: bool = True
    max_auto_spend_usd: float = Field(0.50, ge=0.0, le=5.0)
    require_confirm_above_usd: float = Field(0.50, ge=0.0, le=10.0)
    daily_cap_usd: float = Field(3.00, ge=0.0, le=50.0)
    monthly_budget_usd: float = Field(15.00, ge=1.0, le=200.0)


class BatchQueueDefaults(BaseModel):
    """Feature 7: Playlist & channel batch queue defaults."""

    default_stages: list[Literal["ingest", "asr", "summary", "car_m4a"]] = Field(
        default_factory=lambda: ["ingest", "asr", "summary"]
    )
    max_items_per_playlist: int = Field(25, ge=1, le=200)
    concurrency_local: int = Field(2, ge=1, le=4)
    concurrency_cloud: int = Field(1, ge=1, le=2)
    max_item_cost_usd: float = Field(0.50, ge=0.0, le=5.0)
    max_queue_cost_usd: float = Field(3.00, ge=0.0, le=25.0)


class DeviceModulesConfig(BaseModel):
    """Feature 3: Toggleable feature modules per device."""

    device_profile: Literal["extension_desktop", "web_desktop", "pwa_mobile"]
    read: bool = True
    live_pace: bool = True
    render_pace: bool = True
    car_audio: bool = True
    voice_accent: bool = False  # Off by default on extension; toggleable in Studio
    voice_lipsync: bool = False  # Opt-in only
    batch_queue: bool = True


class EffectiveVideoConfig(BaseModel):
    """Resolved contract merged across Layer 3 -> Layer 1 -> Layer 2."""

    # Feature 1: Channel presets & custom keyterm packs
    channel_preset_id: str | None = None
    keyterm_pack_id: str | None = None
    extra_keyterms: list[str] = Field(default_factory=list, max_length=50)
    asr_provider_chain: list[str] = Field(
        default_factory=lambda: [
            "captions",
            "sarvam:saaras:v4",
            "gemini-3.5-flash",
            "indicconformer",
        ]
    )
    asr_mode: ASRMode = "codemix"
    enable_kikiwake_router: bool = True

    # Feature 2: Custom summary prompt templates & views
    prompt_template_id: str = "tpl_discourse_study"
    llm_provider_chain: list[str] = Field(
        default_factory=lambda: ["gemini_byok", "openai_siwc", "claude_cli", "ollama"]
    )
    default_script_view: ScriptView = "codemix"

    # Features 4, 5, 6
    pacing: PacingConfig = Field(default_factory=PacingConfig)
    car_export: CarExportConfig = Field(default_factory=CarExportConfig)
    compute_budget: ComputeAndBudgetConfig = Field(default_factory=ComputeAndBudgetConfig)

    # Layer 2 per-video range scoping
    chapter_range_start_ms: int | None = None
    chapter_range_end_ms: int | None = None


SYSTEM_DEFAULTS = EffectiveVideoConfig()


def _deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge ``overlay`` into a copy of ``base``."""
    merged = deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def resolve_effective_config(
    *,
    global_settings: dict[str, Any] | None = None,
    channel_preset: dict[str, Any] | None = None,
    quick_preset: dict[str, Any] | None = None,
    video_overrides: dict[str, Any] | None = None,
) -> EffectiveVideoConfig:
    """Resolve the 3-layer effective video config using strict precedence.

    Precedence (lowest -> highest):
    ``SystemDefaults -> global_settings -> channel_preset -> quick_preset -> video.overrides_json``
    """
    merged = SYSTEM_DEFAULTS.model_dump()
    for layer in (global_settings, channel_preset, quick_preset, video_overrides):
        if layer:
            # Strip unknown top-level metadata keys that may live in global_settings (e.g. batch_queue)
            valid_keys = set(EffectiveVideoConfig.model_fields.keys())
            filtered = {k: v for k, v in layer.items() if k in valid_keys}
            merged = _deep_merge(merged, filtered)
    return EffectiveVideoConfig.model_validate(merged)
