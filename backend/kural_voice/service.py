"""Voice Studio service enforcing mandatory 30 s preview & signed 15-min confirmation gate.

HARD BOUNDARY: imports ONLY stdlib, third-party, ``kural_voice.*``, and ``kural_core.contracts``.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import secrets
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field
from ulid import ULID

from kural_core.contracts import (
    CostEstimate,
    MediaRef,
    VoiceJobRecord,
    VoiceServiceDeps,
    micros_to_usd,
)
from kural_voice.pricing import (
    AudioVoiceProviderId,
    LipsyncProviderId,
    estimate_voice_cost,
)
from kural_voice.providers import (
    PartialProviderUsageError,
    TalkingHeadPreFilter,
    VoiceProviderDispatcher,
    extract_audio_slice,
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
            "target_accent": "american",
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
        self._dispatcher = VoiceProviderDispatcher(
            deps.provider_keys,
            http_client=deps.http_client,
        )
        self._tasks: dict[str, asyncio.Task[None]] = {}

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        self._tasks.clear()
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    async def _collect_inputs(
        self,
        video_id: str,
        start_ms: int,
        duration_sec: float,
    ) -> tuple[MediaRef | None, bytes | None, str, str]:
        media_ref = await self.deps.storage.get_media_ref(video_id)
        transcript = await self.deps.storage.get_transcript(video_id)
        end_ms = start_ms + int(round(duration_sec * 1000))
        language_code = (transcript.language_code if transcript else None) or "hi-IN"
        overlapping_text = ""
        if transcript is not None:
            parts = [
                seg.text_codemix
                for seg in transcript.segments
                if seg.end_ms >= start_ms and seg.start_ms <= end_ms
            ]
            if not parts and transcript.segments:
                parts = [seg.text_codemix for seg in transcript.segments[:4]]
            overlapping_text = " ".join(p.strip() for p in parts if p.strip())

        audio_bytes: bytes | None = None
        if media_ref is not None and media_ref.local_path:
            src_path = Path(media_ref.local_path)
            if src_path.is_file():
                with tempfile.TemporaryDirectory(prefix="kural_voice_") as tmpdir:
                    slice_path = Path(tmpdir) / "slice.mp3"
                    try:
                        await extract_audio_slice(
                            src_path,
                            slice_path,
                            start_ms=start_ms,
                            duration_sec=duration_sec,
                        )
                        audio_bytes = slice_path.read_bytes()
                    except asyncio.CancelledError:
                        raise
                    except Exception:  # noqa: BLE001
                        audio_bytes = None
        return media_ref, audio_bytes, overlapping_text, language_code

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

    async def _safe_reconcile(
        self,
        ledger_id: str | None,
        *,
        actual_cost_micros: int,
        units_consumed: float | None = None,
    ) -> bool:
        """Reconcile a reservation without blocking terminal-state cleanup on DB failure."""
        if not ledger_id:
            return True
        try:
            await self.deps.cost_ledger.reconcile_entry(
                str(ledger_id),
                actual_cost_micros=actual_cost_micros,
                units_consumed=units_consumed,
            )
            return True
        except Exception:  # noqa: BLE001
            return False

    async def create_preview(self, req: VoicePreviewRequest) -> VoicePreviewResponse:
        if req.range_end_ms <= req.range_start_ms:
            raise VoiceGateError("range_end_ms must be greater than range_start_ms.", status_code=422)

        full_duration_sec = (req.range_end_ms - req.range_start_ms) / 1000.0
        preview_sec = min(float(req.preview_duration_sec), full_duration_sec)
        if int(round(preview_sec)) < 5:
            raise VoiceGateError("Preview range must be at least 5 seconds.", status_code=422)

        persisted_params = {
            **req.params,
            "talking_head_ratio": req.talking_head_ratio,
            "heygen_precision": req.heygen_precision,
        }
        # Preflight HeyGen preview clip requirement BEFORE reserving or billing audio synthesis.
        if (
            req.lipsync_provider == "heygen"
            and self._dispatcher.has_live_heygen()
            and TalkingHeadPreFilter.should_run_lipsync(persisted_params)
        ):
            try:
                media_preflight = await self.deps.storage.get_media_ref(req.video_id)
                self._dispatcher.resolve_heygen_video_url(
                    media_preflight,
                    persisted_params,
                    is_preview=True,
                    requested_duration_sec=preview_sec,
                )
            except RuntimeError as exc:
                raise VoiceGateError(str(exc), status_code=422) from exc

        audio_preview_est = estimate_voice_cost(
            audio_provider=req.audio_provider,
            duration_sec=preview_sec,
            lipsync_provider=None,
            is_preview=True,
        )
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

        # Validate VoiceJobRecord construction BEFORE reserving budget.
        now = datetime.now(UTC)
        job_id = str(ULID())
        try:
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
        except Exception as exc:  # noqa: BLE001
            raise VoiceGateError(f"Invalid voice preview request: {exc}", status_code=422) from exc

        # Reserve preview allowance atomically before persisting/invoking any vendor API.
        allowed, preview_ledger_id, reason = await self.deps.cost_ledger.reserve_entry(
            video_id=req.video_id,
            category=preview_est.category,
            provider=preview_est.provider,
            units_estimated=preview_est.units_estimated,
            unit_type=preview_est.unit_type,
            estimated_cost_micros=preview_est.estimated_cost_micros,
            is_preview=True,
        )
        if not allowed or preview_ledger_id is None:
            raise VoiceGateError(reason or "Budget cap exceeded for 30s preview.", status_code=409)

        try:
            await self.deps.jobs.create_voice_job(job)
        except BaseException:
            await asyncio.shield(self._safe_reconcile(preview_ledger_id, actual_cost_micros=0))
            raise

        billed_micros = 0
        try:
            media_ref, audio_bytes, text_excerpt, lang_code = await self._collect_inputs(
                req.video_id, req.preview_start_ms, preview_sec
            )
            src_path = Path(media_ref.local_path) if media_ref and media_ref.local_path else None
            out_bytes, ext, used_live = await self._dispatcher.synthesize_audio(
                req.audio_provider,
                job_id=job_id,
                audio_bytes=audio_bytes,
                filename=f"{job_id}_preview.mp3",
                transcript_text=text_excerpt,
                language_code=lang_code,
                params=persisted_params,
                is_preview=True,
                source_path=src_path,
                range_start_ms=req.preview_start_ms,
                duration_sec=preview_sec,
            )
            billed_micros = audio_preview_est.estimated_cost_micros
            if req.lipsync_provider and used_live:
                out_bytes, ext, ls_live = await self._dispatcher.synthesize_lipsync(
                    req.lipsync_provider,
                    job_id=job_id,
                    audio_bytes=out_bytes,
                    media_ref=media_ref,
                    params=persisted_params,
                    is_preview=True,
                    requested_duration_sec=preview_sec,
                )
                if ls_live:
                    billed_micros = preview_est.estimated_cost_micros
            elif req.lipsync_provider and not used_live:
                ext = "mp4"
                out_bytes = (
                    f"KURAL_VOICE_PREVIEW:{job_id}:{req.audio_provider}:{req.lipsync_provider}".encode()
                )
            else:
                billed_micros = preview_est.estimated_cost_micros
            rel_path = f"voice_previews/{job_id}_preview.{ext}"
            saved_path = await self.deps.storage.save_asset(rel_path, out_bytes)
        except asyncio.CancelledError:
            await asyncio.shield(
                self._safe_reconcile(preview_ledger_id, actual_cost_micros=billed_micros)
            )
            with contextlib.suppress(Exception):
                await asyncio.shield(
                    self.deps.jobs.update_voice_job(
                        job.model_copy(
                            update={
                                "status": "cancelled",
                                "actual_cost_micros": billed_micros,
                                "completed_at": datetime.now(UTC),
                            }
                        )
                    )
                )
            raise
        except PartialProviderUsageError as exc:
            billed_micros = int(round(audio_preview_est.estimated_cost_micros * exc.completed_ratio))
            await self._safe_reconcile(preview_ledger_id, actual_cost_micros=billed_micros)
            with contextlib.suppress(Exception):
                await self.deps.jobs.update_voice_job(
                    job.model_copy(
                        update={
                            "status": "failed",
                            "actual_cost_micros": billed_micros,
                            "error_message": str(exc)[:500],
                            "completed_at": datetime.now(UTC),
                        }
                    )
                )
            raise VoiceGateError(str(exc)[:500], status_code=502) from exc
        except ValueError as exc:
            await self._safe_reconcile(preview_ledger_id, actual_cost_micros=billed_micros)
            with contextlib.suppress(Exception):
                await self.deps.jobs.update_voice_job(
                    job.model_copy(
                        update={
                            "status": "failed",
                            "actual_cost_micros": billed_micros,
                            "error_message": str(exc)[:500],
                            "completed_at": datetime.now(UTC),
                        }
                    )
                )
            # If audio spend already occurred (e.g. malformed upstream JSON), report 502 instead of 422.
            raise VoiceGateError(
                str(exc)[:500],
                status_code=502 if billed_micros > 0 else 422,
            ) from exc
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text.strip()[:300] or str(exc)
            msg = f"Voice provider error ({exc.response.status_code}): {detail}"
            await self._safe_reconcile(preview_ledger_id, actual_cost_micros=billed_micros)
            with contextlib.suppress(Exception):
                await self.deps.jobs.update_voice_job(
                    job.model_copy(
                        update={
                            "status": "failed",
                            "actual_cost_micros": billed_micros,
                            "error_message": msg[:500],
                            "completed_at": datetime.now(UTC),
                        }
                    )
                )
            raise VoiceGateError(msg[:500], status_code=502) from exc
        except RuntimeError as exc:
            msg = str(exc)[:500]
            await self._safe_reconcile(preview_ledger_id, actual_cost_micros=billed_micros)
            with contextlib.suppress(Exception):
                await self.deps.jobs.update_voice_job(
                    job.model_copy(
                        update={
                            "status": "failed",
                            "actual_cost_micros": billed_micros,
                            "error_message": msg,
                            "completed_at": datetime.now(UTC),
                        }
                    )
                )
            raise VoiceGateError(msg, status_code=502) from exc
        except Exception as exc:
            await self._safe_reconcile(preview_ledger_id, actual_cost_micros=billed_micros)
            with contextlib.suppress(Exception):
                await self.deps.jobs.update_voice_job(
                    job.model_copy(
                        update={
                            "status": "failed",
                            "actual_cost_micros": billed_micros,
                            "error_message": str(exc)[:500],
                            "completed_at": datetime.now(UTC),
                        }
                    )
                )
            raise

        token, token_hash = mint_confirmation_token(self.deps.secret_key, job_id)
        expires_at = now + timedelta(minutes=self.deps.confirmation_ttl_minutes)
        job = await self.deps.jobs.update_voice_job(
            job.model_copy(
                update={
                    "status": "awaiting_confirmation",
                    "preview_asset_path": saved_path,
                    "confirmation_token_hash": token_hash,
                    "confirmation_expires_at": expires_at,
                    "actual_cost_micros": billed_micros,
                }
            )
        )
        await self._safe_reconcile(preview_ledger_id, actual_cost_micros=billed_micros)

        return VoicePreviewResponse(
            job=job,
            preview_url=f"/api/voice/assets/{saved_path}",
            preview_cost_micros=billed_micros,
            preview_cost_usd=micros_to_usd(billed_micros),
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

        # Reserve budget atomically before confirming so concurrent jobs cannot overspend.
        full_dur_sec = max(1.0, (job.range_end_ms - job.range_start_ms) / 1000.0)
        # Preflight HeyGen full-run clip eligibility BEFORE reserving or starting paid audio.
        if (
            job.lipsync_provider == "heygen"
            and self._dispatcher.has_live_heygen()
            and TalkingHeadPreFilter.should_run_lipsync(job.params_json)
        ):
            try:
                media_preflight = await self.deps.storage.get_media_ref(job.video_id)
                self._dispatcher.resolve_heygen_video_url(
                    media_preflight,
                    job.params_json,
                    is_preview=False,
                    requested_duration_sec=full_dur_sec,
                )
            except RuntimeError as exc:
                raise VoiceGateError(str(exc), status_code=422) from exc
        full_est = estimate_voice_cost(
            audio_provider=job.audio_provider,
            duration_sec=full_dur_sec,
            lipsync_provider=job.lipsync_provider,
            talking_head_ratio=float(job.params_json.get("talking_head_ratio", 0.60)),
            heygen_precision=bool(job.params_json.get("heygen_precision", False)),
            is_preview=False,
        )
        allowed, ledger_id, reason = await self.deps.cost_ledger.reserve_entry(
            video_id=job.video_id,
            category=full_est.category,
            provider=full_est.provider,
            units_estimated=full_est.units_estimated,
            unit_type=full_est.unit_type,
            estimated_cost_micros=job.estimated_cost_micros,
            is_preview=False,
        )
        if not allowed or ledger_id is None:
            raise VoiceGateError(reason or "Budget cap exceeded for full Voice run.", status_code=409)

        confirmed = job.model_copy(
            update={
                "status": "confirmed_queued",
                "confirmed_at": ts,
                "confirmation_token_hash": None,  # One-time use: burn token after confirmation
                "params_json": {**job.params_json, "full_ledger_id": ledger_id},
            }
        )
        # Compare-and-swap guarantees concurrent confirmations can never execute a paid job twice.
        try:
            swapped = await self.deps.jobs.compare_and_swap_voice_job("awaiting_confirmation", confirmed)
        except BaseException:
            await asyncio.shield(self._safe_reconcile(ledger_id, actual_cost_micros=0))
            raise
        if not swapped:
            await self._safe_reconcile(ledger_id, actual_cost_micros=0)
            raise VoiceGateError(
                f"Voice job '{job_id}' was already confirmed or cancelled.",
                status_code=409,
            )
        if self.deps.auto_execute_confirmed:
            task = asyncio.create_task(
                self.execute_confirmed_job(confirmed.id),
                name=f"kural-voice-{confirmed.id}",
            )
            self._tasks[confirmed.id] = task
            task.add_done_callback(lambda _t, jid=confirmed.id: self._tasks.pop(jid, None))
        return confirmed

    async def execute_confirmed_job(self, job_id: str) -> VoiceJobRecord | None:
        """Execute a confirmed full-length Voice/GPU job (never runs without preview + confirm)."""
        job = await self.deps.jobs.get_voice_job(job_id)
        if (
            job is None
            or job.status != "confirmed_queued"
            or not job.preview_asset_path
            or job.confirmed_at is None
        ):
            return None

        running = job.model_copy(update={"status": "running"})
        if not await self.deps.jobs.compare_and_swap_voice_job("confirmed_queued", running):
            return None

        full_ledger_id = job.params_json.get("full_ledger_id")
        full_dur_sec = max(1.0, (job.range_end_ms - job.range_start_ms) / 1000.0)
        audio_only_est = estimate_voice_cost(
            audio_provider=job.audio_provider,
            duration_sec=full_dur_sec,
            lipsync_provider=None,
            is_preview=False,
        )
        full_est = estimate_voice_cost(
            audio_provider=job.audio_provider,
            duration_sec=full_dur_sec,
            lipsync_provider=job.lipsync_provider,
            talking_head_ratio=float(job.params_json.get("talking_head_ratio", 0.60)),
            heygen_precision=bool(job.params_json.get("heygen_precision", False)),
            is_preview=False,
        )
        if not full_ledger_id:
            allowed, new_lid, reason = await self.deps.cost_ledger.reserve_entry(
                video_id=job.video_id,
                category=full_est.category,
                provider=full_est.provider,
                units_estimated=full_est.units_estimated,
                unit_type=full_est.unit_type,
                estimated_cost_micros=full_est.estimated_cost_micros,
                is_preview=False,
            )
            if not allowed or new_lid is None:
                failed = running.model_copy(
                    update={
                        "status": "failed",
                        "error_message": reason or "Budget cap exceeded.",
                        "completed_at": datetime.now(UTC),
                    }
                )
                return await self.deps.jobs.update_voice_job(failed)
            full_ledger_id = new_lid

        billed_stage_micros = 0
        saved_out: str | None = None
        try:
            media_ref, audio_bytes, text_excerpt, lang_code = await self._collect_inputs(
                job.video_id, job.range_start_ms, full_dur_sec
            )
            src_path = Path(media_ref.local_path) if media_ref and media_ref.local_path else None
            out_bytes, ext, _audio_live = await self._dispatcher.synthesize_audio(
                job.audio_provider,
                job_id=job.id,
                audio_bytes=audio_bytes,
                filename=f"{job.id}.mp3",
                transcript_text=text_excerpt,
                language_code=lang_code,
                params=job.params_json,
                is_preview=False,
                source_path=src_path,
                range_start_ms=job.range_start_ms,
                duration_sec=full_dur_sec,
            )
            # Track audio stage spend immediately before optional lip-sync or storage.
            billed_stage_micros = audio_only_est.estimated_cost_micros
            if job.lipsync_provider:
                out_bytes, ext, _ls_live = await self._dispatcher.synthesize_lipsync(
                    job.lipsync_provider,
                    job_id=job.id,
                    audio_bytes=out_bytes,
                    media_ref=media_ref,
                    params=job.params_json,
                    is_preview=False,
                    requested_duration_sec=full_dur_sec,
                )
            billed_stage_micros = full_est.estimated_cost_micros
            rel_path = f"voice_outputs/{job.id}.{ext}"
            saved_out = await self.deps.storage.save_asset(rel_path, out_bytes)
        except asyncio.CancelledError:
            await asyncio.shield(
                self._safe_reconcile(str(full_ledger_id), actual_cost_micros=billed_stage_micros)
            )
            with contextlib.suppress(Exception):
                latest = await asyncio.shield(self.deps.jobs.get_voice_job(job.id))
                if latest is not None:
                    next_status = "cancelled" if latest.status == "cancelled" else "cancelled"
                    await asyncio.shield(
                        self.deps.jobs.update_voice_job(
                            latest.model_copy(
                                update={
                                    "status": next_status,
                                    "actual_cost_micros": latest.actual_cost_micros + billed_stage_micros,
                                    "completed_at": latest.completed_at or datetime.now(UTC),
                                }
                            )
                        )
                    )
            raise
        except PartialProviderUsageError as exc:
            billed_stage_micros = int(round(audio_only_est.estimated_cost_micros * exc.completed_ratio))
            await self._safe_reconcile(str(full_ledger_id), actual_cost_micros=billed_stage_micros)
            latest = await self.deps.jobs.get_voice_job(job.id)
            if latest is None:
                return None
            next_status = "cancelled" if latest.status == "cancelled" else "failed"
            return await self.deps.jobs.update_voice_job(
                latest.model_copy(
                    update={
                        "status": next_status,
                        "actual_cost_micros": latest.actual_cost_micros + billed_stage_micros,
                        "error_message": str(exc)[:500],
                        "completed_at": latest.completed_at or datetime.now(UTC),
                    }
                )
            )
        except Exception as exc:  # noqa: BLE001
            await self._safe_reconcile(str(full_ledger_id), actual_cost_micros=billed_stage_micros)
            latest = await self.deps.jobs.get_voice_job(job.id)
            if latest is None:
                return None
            next_status = "cancelled" if latest.status == "cancelled" else "failed"
            return await self.deps.jobs.update_voice_job(
                latest.model_copy(
                    update={
                        "status": next_status,
                        "actual_cost_micros": latest.actual_cost_micros + billed_stage_micros,
                        "error_message": str(exc)[:500],
                        "completed_at": latest.completed_at or datetime.now(UTC),
                    }
                )
            )

        # Persist completed status & accrued cost once, cleanly decoupled from ledger reconciliation
        # so a transient reconciliation error never marks a completed job failed or double-bills it.
        latest = await self.deps.jobs.get_voice_job(job.id)
        if latest is None:
            await self._safe_reconcile(
                str(full_ledger_id),
                actual_cost_micros=billed_stage_micros,
                units_consumed=full_est.units_estimated,
            )
            return None

        if latest.status == "cancelled":
            saved_terminal = await self.deps.jobs.update_voice_job(
                latest.model_copy(
                    update={
                        "actual_cost_micros": latest.actual_cost_micros + billed_stage_micros,
                        "completed_at": latest.completed_at or datetime.now(UTC),
                    }
                )
            )
        else:
            saved_terminal = await self.deps.jobs.update_voice_job(
                latest.model_copy(
                    update={
                        "status": "completed",
                        "output_asset_path": saved_out,
                        "actual_cost_micros": latest.actual_cost_micros + billed_stage_micros,
                        "completed_at": datetime.now(UTC),
                    }
                )
            )
        await self._safe_reconcile(
            str(full_ledger_id),
            actual_cost_micros=billed_stage_micros,
            units_consumed=full_est.units_estimated,
        )
        return saved_terminal

    async def cancel_job(self, job_id: str) -> VoiceJobRecord:
        task = self._tasks.pop(job_id, None)
        if task is not None and not task.done():
            task.cancel()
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
