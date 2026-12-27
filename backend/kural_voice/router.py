"""FastAPI APIRouter factory for ``kural_voice``.

HARD BOUNDARY: imports ONLY stdlib, third-party, ``kural_voice.*``, and ``kural_core.contracts``.
"""

from __future__ import annotations

import re
from dataclasses import asdict
from pathlib import PurePosixPath
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response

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

_ASSET_MIME_TYPES = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".mp4": "video/mp4",
}
_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


def _build_asset_response(
    data: bytes,
    request: Request,
    *,
    media_type: str,
) -> Response:
    """Serve voice asset bytes with RFC 9110 single byte-range (206 / 416) and HEAD support."""
    total = len(data)
    base_headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, max-age=3600",
    }
    if request.method == "HEAD":
        return Response(
            status_code=200,
            headers={**base_headers, "Content-Length": str(total), "Content-Type": media_type},
        )
    range_header = request.headers.get("range", "").strip()
    if not range_header:
        return Response(
            content=data,
            status_code=200,
            media_type=media_type,
            headers={**base_headers, "Content-Length": str(total)},
        )
    match = _RANGE_RE.match(range_header)
    if not match or total == 0:
        return Response(
            status_code=416,
            headers={**base_headers, "Content-Range": f"bytes */{total}"},
        )
    start_s, end_s = match.group(1), match.group(2)
    if (not start_s and not end_s) or len(start_s) > 20 or len(end_s) > 20:
        return Response(
            status_code=416,
            headers={**base_headers, "Content-Range": f"bytes */{total}"},
        )
    try:
        if start_s == "":
            suffix = int(end_s)
            if suffix <= 0:
                return Response(
                    status_code=416,
                    headers={**base_headers, "Content-Range": f"bytes */{total}"},
                )
            start = max(0, total - suffix)
            end = total - 1
        else:
            start = int(start_s)
            end = min(int(end_s) if end_s else total - 1, total - 1)
    except ValueError:
        return Response(
            status_code=416,
            headers={**base_headers, "Content-Range": f"bytes */{total}"},
        )
    if start >= total or start > end:
        return Response(
            status_code=416,
            headers={**base_headers, "Content-Range": f"bytes */{total}"},
        )
    chunk = data[start : end + 1]
    return Response(
        content=chunk,
        status_code=206,
        media_type=media_type,
        headers={
            **base_headers,
            "Content-Range": f"bytes {start}-{end}/{total}",
            "Content-Length": str(len(chunk)),
        },
    )


def create_voice_router(
    deps: VoiceServiceDeps,
    *,
    service: VoiceService | None = None,
) -> APIRouter:
    """Create a decoupled APIRouter mounted at ``/api/voice`` (or standalone)."""
    router = APIRouter(tags=["voice"])
    svc = service or VoiceService(deps)

    @router.get("/providers")
    async def list_voice_providers() -> dict[str, list[dict[str, Any]]]:
        return {
            "audio_providers": [asdict(p) for p in VOICE_PROVIDERS.values()],
            "lipsync_providers": [asdict(p) for p in LIPSYNC_PROVIDERS.values()],
        }

    @router.post("/estimate", response_model=VoiceEstimateResponse)
    async def estimate_cost(req: VoiceEstimateRequest) -> VoiceEstimateResponse:
        try:
            return svc.estimate(req)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @router.post("/jobs/preview", response_model=VoicePreviewResponse, status_code=201)
    async def create_voice_preview(req: VoicePreviewRequest) -> VoicePreviewResponse:
        try:
            return await svc.create_preview(req)
        except VoiceGateError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.args[0]) from exc

    @router.post("/jobs/{job_id}/confirm", response_model=VoiceJobRecord)
    async def confirm_voice_job(job_id: str, req: VoiceConfirmRequest) -> VoiceJobRecord:
        try:
            return await svc.confirm_job(job_id, req)
        except VoiceGateError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.args[0]) from exc

    @router.get("/assets/{asset_path:path}")
    @router.head("/assets/{asset_path:path}", include_in_schema=False)
    async def stream_voice_asset(asset_path: str, request: Request) -> Response:
        if not asset_path or asset_path.startswith("/") or "\\" in asset_path:
            raise HTTPException(status_code=400, detail="Invalid asset path.")
        pure = PurePosixPath(asset_path)
        if pure.is_absolute() or any(part in {"..", ""} for part in pure.parts):
            raise HTTPException(status_code=400, detail="Invalid asset path traversal.")
        data = await deps.storage.read_asset(pure.as_posix())
        if data is None:
            raise HTTPException(status_code=404, detail="Voice asset not found.")
        media_type = _ASSET_MIME_TYPES.get(pure.suffix.lower(), "application/octet-stream")
        return _build_asset_response(data, request, media_type=media_type)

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
            return await svc.cancel_job(job_id)
        except VoiceGateError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.args[0]) from exc

    return router
