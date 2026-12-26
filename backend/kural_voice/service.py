"""Voice Studio service enforcing mandatory 30 s preview & signed 15-min confirmation gate.

HARD BOUNDARY: imports ONLY stdlib, third-party, ``kural_voice.*``, and ``kural_core.contracts``.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field
from ulid import ULID

from kural_core.contracts import (
    CostEstimate,
    VoiceJobRecord,
    VoiceServiceDeps,
    micros_to_usd,
)
from kural_voice.pricing import (
    AudioVoiceProviderId,
    LipsyncProviderId,
    estimate_voice_cost,
)


class VoiceGateError(Exception):
    """Error raised when mandatory preview, confirmation token, or budget gate fails."""

    def __init__(self, message: str, *, status_code: int = 409) -> None:
        self.status_code = status_code
        super().__init__(message)


class VoicePreviewRequest(BaseModel):
    """Request to synthesize a mandatory 30 s preview before any full-length paid run."""

    video_id: str
    transcript_id: str | None = None
    audio_provider: AudioVoiceProviderId = "elevenlabs_vc_v2"
    lipsync_provider: LipsyncProviderId | None = None
    range_start_ms: int = Field(0, ge=0)
    range_end_ms: int = Field(..., gt=0)
    preview_start_ms: int = Field(0, ge=0)
    preview_duration_sec: int = Field(30, ge=5, le=60)
    talking_head_ratio: float = Field(0.60, ge=0.05, le=1.0)
    heygen_precision: bool = False
    params: dict[str, Any] = Field(
        default_factory=lambda: {
            "target_accent": "US",
            "accent_strength": 65,
            "melody_preservation": 80,
            "cadence_preservation": 85,
        }
    )


class VoicePreviewResponse(BaseModel):
    """Returned after 30 s preview completes; includes 15-min one-time confirmation token."""

    job: VoiceJobRecord
    preview_url: str
    preview_cost_micros: int
    preview_cost_usd: float
    estimated_full_cost_micros: int
    estimated_full_cost_usd: float
    confirmation_token: str
    confirmation_expires_at: datetime


class VoiceConfirmRequest(BaseModel):
    """Explicit user confirmation payload unlocking full-length Voice/GPU execution."""

    confirmation_token: str = Field(..., min_length=16)
    approved_max_cost_micros: int = Field(..., ge=0)


class VoiceEstimateRequest(BaseModel):
    """Dry-run cost estimator request."""

    audio_provider: AudioVoiceProviderId = "elevenlabs_vc_v2"
    duration_sec: float = Field(..., gt=0)
    lipsync_provider: LipsyncProviderId | None = None
    talking_head_ratio: float = Field(0.60, ge=0.05, le=1.0)
    heygen_precision: bool = False


class VoiceEstimateResponse(BaseModel):
    preview_30s: CostEstimate
    full_run: CostEstimate


def mint_confirmation_token(secret_key: str, job_id: str) -> tuple[str, str]:
    """Generate a signed one-time confirmation token and its SHA-256 DB hash."""
    nonce = secrets.token_urlsafe(24)
    sig = hmac.new(
        secret_key.encode("utf-8"),
        f"{job_id}:{nonce}".encode(),
        hashlib.sha256,
    ).hexdigest()[:32]
    token = f"kural_vc_{nonce}.{sig}"
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return token, token_hash


def verify_confirmation_token(
    *,
    secret_key: str,
    job_id: str,
    provided_token: str,
    stored_token_hash: str | None,
) -> bool:
    """Verify both HMAC signature binding to ``job_id`` and constant-time SHA-256 hash match."""
    if not stored_token_hash or not provided_token.startswith("kural_vc_"):
        return False
    body = provided_token[len("kural_vc_") :]
    if "." not in body:
        return False
    nonce, provided_sig = body.rsplit(".", 1)
    expected_sig = hmac.new(
        secret_key.encode("utf-8"),
        f"{job_id}:{nonce}".encode(),
        hashlib.sha256,
    ).hexdigest()[:32]
    if not hmac.compare_digest(provided_sig, expected_sig):
        return False
    provided_hash = hashlib.sha256(provided_token.encode("utf-8")).hexdigest()
    return hmac.compare_digest(provided_hash, stored_token_hash)


class VoiceService:
    """Decoupled Voice & GPU Lip-Sync orchestrator operating exclusively through ``VoiceServiceDeps``."""

    def __init__(self, deps: VoiceServiceDeps) -> None:
        self.deps = deps

    def estimate(self, req: VoiceEstimateRequest) -> VoiceEstimateResponse:
        preview_est = estimate_voice_cost(
            audio_provider=req.audio_provider,
            duration_sec=min(30.0, req.duration_sec),
            lipsync_provider=req.lipsync_provider,
            talking_head_ratio=req.talking_head_ratio,
            heygen_precision=req.heygen_precision,
            is_preview=True,
        )
        full_est = estimate_voice_cost(
            audio_provider=req.audio_provider,
            duration_sec=req.duration_sec,
            lipsync_provider=req.lipsync_provider,
            talking_head_ratio=req.talking_head_ratio,
            heygen_precision=req.heygen_precision,
            is_preview=False,
        )
        return VoiceEstimateResponse(preview_30s=preview_est, full_run=full_est)

    async def create_preview(self, req: VoicePreviewRequest) -> VoicePreviewResponse:
        if req.range_end_ms <= req.range_start_ms:
            raise VoiceGateError("range_end_ms must be greater than range_start_ms.", status_code=422)

        full_duration_sec = (req.range_end_ms - req.range_start_ms) / 1000.0
        preview_sec = min(float(req.preview_duration_sec), full_duration_sec)

        preview_est = estimate_voice_cost(
            audio_provider=req.audio_provider,
            duration_sec=preview_sec,
            lipsync_provider=req.lipsync_provider,
            talking_head_ratio=req.talking_head_ratio,
            heygen_precision=req.heygen_precision,
            is_preview=True,
        )
        full_est = estimate_voice_cost(
            audio_provider=req.audio_provider,
            duration_sec=full_duration_sec,
            lipsync_provider=req.lipsync_provider,
            talking_head_ratio=req.talking_head_ratio,
            heygen_precision=req.heygen_precision,
            is_preview=False,
        )

        allowed, reason = await self.deps.cost_ledger.check_budget(
            preview_est.estimated_cost_micros,
            video_id=req.video_id,
            is_preview=True,
        )
        if not allowed:
            raise VoiceGateError(reason or "Budget cap exceeded for 30s preview.", status_code=409)

        now = datetime.now(UTC)
        job_id = str(ULID())
        persisted_params = {
            **req.params,
            "talking_head_ratio": req.talking_head_ratio,
            "heygen_precision": req.heygen_precision,
        }
        job = VoiceJobRecord(
            id=job_id,
            video_id=req.video_id,
            transcript_id=req.transcript_id,
            audio_provider=req.audio_provider,
            lipsync_provider=req.lipsync_provider,
            range_start_ms=req.range_start_ms,
            range_end_ms=req.range_end_ms,
            params_json=persisted_params,
            status="preview_running",
            preview_start_ms=req.preview_start_ms,
            preview_duration_sec=int(round(preview_sec)),
            preview_asset_path=None,
            estimated_cost_micros=full_est.estimated_cost_micros,
            created_at=now,
        )
        await self.deps.jobs.create_voice_job(job)

        # Persist preview sample asset (real vendor audio/video bytes when API keys are live)
        ext = "mp4" if req.lipsync_provider else "m4a"
        rel_path = f"voice_previews/{job_id}_preview.{ext}"
        placeholder_header = (
            f"KURAL_VOICE_PREVIEW:{job_id}:{req.audio_provider}:{req.lipsync_provider or 'audio_only'}".encode()
        )
        saved_path = await self.deps.storage.save_asset(rel_path, placeholder_header)

        token, token_hash = mint_confirmation_token(self.deps.secret_key, job_id)
        expires_at = now + timedelta(minutes=self.deps.confirmation_ttl_minutes)

        job = job.model_copy(
            update={
                "status": "awaiting_confirmation",
                "preview_asset_path": saved_path,
                "confirmation_token_hash": token_hash,
                "confirmation_expires_at": expires_at,
                "actual_cost_micros": preview_est.estimated_cost_micros,
            }
        )
        job = await self.deps.jobs.update_voice_job(job)

        await self.deps.cost_ledger.record_entry(
            video_id=req.video_id,
            category=preview_est.category,
            provider=preview_est.provider,
            units_consumed=preview_est.units_estimated,
            unit_type=preview_est.unit_type,
            estimated_cost_micros=preview_est.estimated_cost_micros,
            actual_cost_micros=preview_est.estimated_cost_micros,
            is_preview=True,
        )

        return VoicePreviewResponse(
            job=job,
            preview_url=f"/api/voice/assets/{saved_path}",
            preview_cost_micros=preview_est.estimated_cost_micros,
            preview_cost_usd=micros_to_usd(preview_est.estimated_cost_micros),
            estimated_full_cost_micros=full_est.estimated_cost_micros,
            estimated_full_cost_usd=micros_to_usd(full_est.estimated_cost_micros),
            confirmation_token=token,
            confirmation_expires_at=expires_at,
        )

    async def confirm_job(
        self,
        job_id: str,
        req: VoiceConfirmRequest,
        *,
        now: datetime | None = None,
    ) -> VoiceJobRecord:
        """Verify mandatory preview asset, signed 15-min token, and approved dollar ceiling."""
        ts = now or datetime.now(UTC)
        job = await self.deps.jobs.get_voice_job(job_id)
        if job is None:
            raise VoiceGateError(f"Voice job '{job_id}' not found.", status_code=404)

        if job.status != "awaiting_confirmation":
            raise VoiceGateError(
                f"Voice job '{job_id}' cannot be confirmed from status '{job.status}'.",
                status_code=409,
            )

        if not job.preview_asset_path or not await self.deps.storage.asset_exists(job.preview_asset_path):
            raise VoiceGateError(
                "Cannot confirm full Voice run without a completed 30-second preview asset.",
                status_code=409,
            )

        if not verify_confirmation_token(
            secret_key=self.deps.secret_key,
            job_id=job.id,
            provided_token=req.confirmation_token,
            stored_token_hash=job.confirmation_token_hash,
        ):
            raise VoiceGateError("Invalid or tampered confirmation token.", status_code=403)

        if job.confirmation_expires_at is None:
            raise VoiceGateError("Confirmation token expiry is missing.", status_code=403)
        expires = (
            job.confirmation_expires_at
            if job.confirmation_expires_at.tzinfo is not None
            else job.confirmation_expires_at.replace(tzinfo=UTC)
        )
        if ts > expires:
            raise VoiceGateError("Confirmation token has expired (15-minute TTL).", status_code=403)

        if req.approved_max_cost_micros < job.estimated_cost_micros:
            raise VoiceGateError(
                f"Approved cap (${micros_to_usd(req.approved_max_cost_micros):.4f}) is below "
                f"estimated full run cost (${micros_to_usd(job.estimated_cost_micros):.4f}).",
                status_code=409,
            )

        allowed, reason = await self.deps.cost_ledger.check_budget(
            job.estimated_cost_micros,
            video_id=job.video_id,
            is_preview=False,
        )
        if not allowed:
            raise VoiceGateError(reason or "Budget cap exceeded for full Voice run.", status_code=409)

        confirmed = job.model_copy(
            update={
                "status": "confirmed_queued",
                "confirmed_at": ts,
                "confirmation_token_hash": None,  # One-time use: burn token after confirmation
            }
        )
        return await self.deps.jobs.update_voice_job(confirmed)

    async def cancel_job(self, job_id: str) -> VoiceJobRecord:
        job = await self.deps.jobs.get_voice_job(job_id)
        if job is None:
            raise VoiceGateError(f"Voice job '{job_id}' not found.", status_code=404)
        if job.status in {"completed", "cancelled"}:
            return job
        updated = job.model_copy(
            update={
                "status": "cancelled",
                "confirmation_token_hash": None,
                "completed_at": datetime.now(UTC),
            }
        )
        return await self.deps.jobs.update_voice_job(updated)
