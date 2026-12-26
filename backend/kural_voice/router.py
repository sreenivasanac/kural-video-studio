"""FastAPI APIRouter factory for ``kural_voice``.

HARD BOUNDARY: imports ONLY stdlib, third-party, ``kural_voice.*``, and ``kural_core.contracts``.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from kural_core.contracts import VoiceJobRecord, VoiceServiceDeps
from kural_voice.pricing import LIPSYNC_PROVIDERS, VOICE_PROVIDERS
from kural_voice.service import (
    VoiceConfirmRequest,
    VoiceEstimateRequest,
    VoiceEstimateResponse,
    VoiceGateError,
    VoicePreviewRequest,
    VoicePreviewResponse,
    VoiceService,
)


def create_voice_router(deps: VoiceServiceDeps) -> APIRouter:
    """Create a decoupled APIRouter mounted at ``/api/voice`` (or standalone)."""
    router = APIRouter(tags=["voice"])
    service = VoiceService(deps)

    @router.get("/providers")
    async def list_voice_providers() -> dict[str, list[dict[str, Any]]]:
        return {
            "audio_providers": [asdict(p) for p in VOICE_PROVIDERS.values()],
            "lipsync_providers": [asdict(p) for p in LIPSYNC_PROVIDERS.values()],
        }

    @router.post("/estimate", response_model=VoiceEstimateResponse)
    async def estimate_cost(req: VoiceEstimateRequest) -> VoiceEstimateResponse:
        try:
            return service.estimate(req)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.post("/jobs/preview", response_model=VoicePreviewResponse, status_code=201)
    async def create_voice_preview(req: VoicePreviewRequest) -> VoicePreviewResponse:
        try:
            return await service.create_preview(req)
        except VoiceGateError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.args[0]) from exc

    @router.post("/jobs/{job_id}/confirm", response_model=VoiceJobRecord)
    async def confirm_voice_job(job_id: str, req: VoiceConfirmRequest) -> VoiceJobRecord:
        try:
            return await service.confirm_job(job_id, req)
        except VoiceGateError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.args[0]) from exc

    @router.get("/jobs", response_model=list[VoiceJobRecord])
    async def list_voice_jobs(video_id: str | None = Query(default=None)) -> list[VoiceJobRecord]:
        return await deps.jobs.list_voice_jobs(video_id=video_id)

    @router.get("/jobs/{job_id}", response_model=VoiceJobRecord)
    async def get_voice_job(job_id: str) -> VoiceJobRecord:
        job = await deps.jobs.get_voice_job(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Voice job '{job_id}' not found.")
        return job

    @router.post("/jobs/{job_id}/cancel", response_model=VoiceJobRecord)
    async def cancel_voice_job(job_id: str) -> VoiceJobRecord:
        try:
            return await service.cancel_job(job_id)
        except VoiceGateError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.args[0]) from exc

    return router
