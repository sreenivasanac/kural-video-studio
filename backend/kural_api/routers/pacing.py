"""Pacing estimator, async Render jobs, unified job status, and SSE keepalive stream router."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from kural_api.deps import get_app_settings, get_db_session, require_scope
from kural_api.render_worker import decide_compute_routing
from kural_api.routers.rss import _resolve_media_path, stream_file_with_range
from kural_api.routers.videos import _segment_to_contract, resolve_video_effective_config
from kural_api.schemas import (
    PacingEstimateRequest,
    PacingEstimateResponse,
    RenderJobCreateRequest,
    RenderJobResponse,
    UnifiedJobStatusResponse,
)
from kural_core.config import AppSettings
from kural_core.contracts import PacingConfig, TranscriptSegmentContract
from kural_core.models import (
    PairedDaemon,
    RenderJob,
    Transcript,
    TranscriptSegment,
    User,
    Video,
    VoiceJob,
)
from kural_pacing.planner import estimate_pacing_savings

router = APIRouter(prefix="/api", tags=["pacing"])

SSE_KEEPALIVE_INTERVAL_SEC = 15.0
TERMINAL_JOB_STATES = frozenset({"completed", "failed", "cancelled"})


async def _load_video_segments(
    session: AsyncSession, video_id: str
) -> tuple[str | None, list[TranscriptSegmentContract]]:
    trn = await session.scalar(
        select(Transcript)
        .where(Transcript.video_id == video_id, Transcript.is_active.is_(True))
        .order_by(Transcript.created_at.desc())
    )
    if trn is None:
        return None, []
    segs = list(
        (
            await session.scalars(
                select(TranscriptSegment)
                .where(TranscriptSegment.transcript_id == trn.id)
                .order_by(TranscriptSegment.seq.asc())
            )
        ).all()
    )
    return trn.id, [_segment_to_contract(s) for s in segs]


def _render_job_dto(row: RenderJob) -> RenderJobResponse:
    return RenderJobResponse(
        id=row.id,
        video_id=row.video_id,
        transcript_id=row.transcript_id,
        job_type=row.job_type,
        compute_target=row.compute_target,
        params_json=row.params_json or {},
        status=row.status,
        progress_pct=row.progress_pct,
        output_path=row.output_path,
        output_duration_sec=row.output_duration_sec,
        output_bytes=row.output_bytes,
        time_map_json=row.time_map_json,
        in_rss_feed=row.in_rss_feed,
        error_message=row.error_message,
        created_at=row.created_at,
        completed_at=row.completed_at,
    )


async def _compute_video_pacing(
    session: AsyncSession,
    video_id: str,
    pacing_overrides: dict[str, Any] | None = None,
) -> tuple[Video, str | None, PacingConfig, Any]:
    video = await session.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="Video not found.")
    eff = await resolve_video_effective_config(session, video)
    pacing_dict = eff.pacing.model_dump()
    if pacing_overrides:
        pacing_dict.update(pacing_overrides)
    pacing_cfg = PacingConfig.model_validate(pacing_dict)
    trn_id, segs = await _load_video_segments(session, video_id)
    duration_ms = (video.duration_sec or 0) * 1000
    if duration_ms <= 0 and segs:
        duration_ms = segs[-1].end_ms
    estimate = estimate_pacing_savings(duration_ms, segs, pacing_cfg)
    return video, trn_id, pacing_cfg, estimate


@router.get("/videos/{video_id}/pacing/estimate", response_model=PacingEstimateResponse)
async def get_pacing_estimate(
    video_id: str,
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> PacingEstimateResponse:
    video, _trn_id, _cfg, estimate = await _compute_video_pacing(session, video_id)
    return PacingEstimateResponse(video_id=video.id, estimate=estimate)


@router.post("/videos/{video_id}/pacing/estimate", response_model=PacingEstimateResponse)
async def post_pacing_estimate(
    video_id: str,
    payload: PacingEstimateRequest,
    _user: User = Depends(require_scope("pace")),
    session: AsyncSession = Depends(get_db_session),
) -> PacingEstimateResponse:
    video, _trn_id, _cfg, estimate = await _compute_video_pacing(
        session, video_id, pacing_overrides=payload.pacing_overrides
    )
    return PacingEstimateResponse(video_id=video.id, estimate=estimate)


@router.post(
    "/videos/{video_id}/render",
    response_model=RenderJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_render_job(
    video_id: str,
    payload: RenderJobCreateRequest,
    request: Request,
    _user: User = Depends(require_scope("pace")),
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> RenderJobResponse:
    video, trn_id, pacing_cfg, estimate = await _compute_video_pacing(
        session, video_id, pacing_overrides=payload.pacing_overrides
    )

    daemon_hub = getattr(request.app.state, "daemon_hub", None)
    ws_online = daemon_hub.is_online() if daemon_hub is not None else False
    cutoff = datetime.now(UTC) - timedelta(seconds=45)
    db_online = bool(
        await session.scalar(
            select(func.count(PairedDaemon.id)).where(PairedDaemon.last_heartbeat_at >= cutoff)
        )
    )
    daemon_online = ws_online or db_online
    effective_target, initial_status = decide_compute_routing(
        payload.job_type, payload.compute_target, daemon_online
    )

    job = RenderJob(
        video_id=video.id,
        transcript_id=trn_id,
        job_type=payload.job_type,
        compute_target=effective_target,
        params_json={
            "pacing": pacing_cfg.model_dump(),
            "chapter_range_start_ms": payload.chapter_range_start_ms,
            "chapter_range_end_ms": payload.chapter_range_end_ms,
        },
        status=initial_status,
        progress_pct=0,
        output_duration_sec=max(1, estimate.paced_duration_ms // 1000)
        if estimate.paced_duration_ms
        else None,
        time_map_json=estimate.time_map,
        in_rss_feed=payload.in_rss_feed or payload.job_type == "rss_publish",
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)

    # Server RenderWorker only executes hetzner_cpu jobs. local_daemon jobs notify paired Macs via WS.
    cache = video.media_cache_json or {}
    cached_key = "video_local_path" if payload.job_type == "pace_mp4" else "local_path"
    has_cached = bool(cache.get(cached_key) and Path(str(cache[cached_key])).exists())
    render_worker = getattr(request.app.state, "render_worker", None)
    if effective_target == "hetzner_cpu":
        if (
            render_worker is not None
            and initial_status == "queued"
            and (has_cached or settings.kural_auto_render_download)
        ):
            render_worker.enqueue(job.id)
    elif daemon_hub is not None and initial_status == "queued":
        await daemon_hub.broadcast({"type": "job_available", "job_ids": [job.id]})

    return _render_job_dto(job)


@router.get("/renders/{job_id}/media")
@router.head("/renders/{job_id}/media", include_in_schema=False)
async def stream_render_media(
    job_id: str,
    request: Request,
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> Response:
    job = await session.get(RenderJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Render job '{job_id}' not found.")
    if job.status != "completed" or not job.output_path:
        raise HTTPException(status_code=409, detail=f"Render job is '{job.status}', media not ready.")
    media_path = _resolve_media_path(job.output_path, settings.media_path)
    media_type = "video/mp4" if job.job_type == "pace_mp4" or media_path.suffix == ".mp4" else "audio/mp4"
    return stream_file_with_range(
        media_path,
        request,
        media_type=media_type,
        download_filename=media_path.name,
    )


@router.get("/renders", response_model=list[RenderJobResponse])
async def list_render_jobs(
    video_id: str | None = Query(default=None),
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> list[RenderJobResponse]:
    stmt = select(RenderJob).order_by(RenderJob.created_at.desc())
    if video_id is not None:
        stmt = stmt.where(RenderJob.video_id == video_id)
    rows = list((await session.scalars(stmt)).all())
    return [_render_job_dto(r) for r in rows]


@router.post("/renders/{job_id}/cancel", response_model=RenderJobResponse)
async def cancel_render_job(
    job_id: str,
    request: Request,
    _user: User = Depends(require_scope("pace")),
    session: AsyncSession = Depends(get_db_session),
) -> RenderJobResponse:
    row = await session.get(RenderJob, job_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"Render job '{job_id}' not found.")
    if row.status not in TERMINAL_JOB_STATES:
        row.status = "cancelled"
        row.completed_at = datetime.now(UTC)
        await session.commit()
        await session.refresh(row)
        render_worker = getattr(request.app.state, "render_worker", None)
        if render_worker is not None:
            render_worker.cancel(job_id)
    return _render_job_dto(row)


async def _lookup_unified_job(
    session: AsyncSession, job_id: str
) -> UnifiedJobStatusResponse | None:
    render = await session.get(RenderJob, job_id)
    if render is not None:
        return UnifiedJobStatusResponse(
            id=render.id,
            kind="render",
            video_id=render.video_id,
            status=render.status,
            progress_pct=render.progress_pct,
            output_path=render.output_path,
            error_message=render.error_message,
            created_at=render.created_at,
            completed_at=render.completed_at,
            details={
                "job_type": render.job_type,
                "compute_target": render.compute_target,
                "output_duration_sec": render.output_duration_sec,
                "in_rss_feed": render.in_rss_feed,
            },
        )
    voice = await session.get(VoiceJob, job_id)
    if voice is not None:
        pct_map = {
            "preview_running": 20,
            "awaiting_confirmation": 35,
            "confirmed_queued": 45,
            "running": 70,
            "completed": 100,
            "failed": 100,
            "cancelled": 100,
        }
        return UnifiedJobStatusResponse(
            id=voice.id,
            kind="voice",
            video_id=voice.video_id,
            status=voice.status,
            progress_pct=pct_map.get(voice.status, 0),
            output_path=voice.output_asset_path or voice.preview_asset_path,
            error_message=voice.error_message,
            created_at=voice.created_at,
            completed_at=voice.completed_at,
            details={
                "audio_provider": voice.audio_provider,
                "lipsync_provider": voice.lipsync_provider,
                "estimated_cost_micros": voice.estimated_cost_micros,
                "actual_cost_micros": voice.actual_cost_micros,
            },
        )
    return None


@router.get("/jobs/{job_id}", response_model=UnifiedJobStatusResponse)
async def get_job_status(
    job_id: str,
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> UnifiedJobStatusResponse:
    job = await _lookup_unified_job(session, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return job


@router.get("/events/jobs/{job_id}")
async def stream_job_events(
    job_id: str,
    request: Request,
    once: bool = Query(default=False, description="Emit current status + keepalive and close."),
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> StreamingResponse:
    initial = await _lookup_unified_job(session, job_id)
    if initial is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    session_factory = request.app.state.session_factory

    async def _event_generator() -> AsyncIterator[str]:
        yield f"event: status\ndata: {json.dumps(initial.model_dump(mode='json'))}\n\n"
        yield ": keepalive\n\n"
        if once or initial.status in TERMINAL_JOB_STATES:
            return

        last_payload = initial.model_dump(mode="json")
        loop_elapsed = 0.0
        while not await request.is_disconnected():
            await asyncio.sleep(1.0)
            loop_elapsed += 1.0
            async with session_factory() as poll_sess:
                current = await _lookup_unified_job(poll_sess, job_id)
            if current is None:
                return
            current_payload = current.model_dump(mode="json")
            if current_payload != last_payload:
                yield f"event: status\ndata: {json.dumps(current_payload)}\n\n"
                last_payload = current_payload
                loop_elapsed = 0.0
                if current.status in TERMINAL_JOB_STATES:
                    return
            elif loop_elapsed >= SSE_KEEPALIVE_INTERVAL_SEC:
                yield ": keepalive\n\n"
                loop_elapsed = 0.0

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
