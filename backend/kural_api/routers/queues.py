"""Batch queues CRUD + pause / resume / cancel / retry lifecycle router."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from kural_api.deps import get_app_settings, get_db_session, require_scope
from kural_api.schemas import BatchQueueCreateRequest, BatchQueueItemResponse, BatchQueueResponse
from kural_core.config import AppSettings
from kural_core.ingestion import YtDlpWrapper, parse_source_url
from kural_core.models import BatchQueue, BatchQueueItem, ChannelPreset, GlobalSettings, User

router = APIRouter(prefix="/api/queues", tags=["queues"])


def _queue_dto(row: BatchQueue) -> BatchQueueResponse:
    return BatchQueueResponse(
        id=row.id,
        name=row.name,
        source_type=row.source_type,
        source_url=row.source_url,
        preset_id=row.preset_id,
        pipeline_stages=list(row.pipeline_stages_json or []),
        status=row.status,
        concurrency=row.concurrency,
        max_item_cost_micros=row.max_item_cost_micros,
        max_total_cost_micros=row.max_total_cost_micros,
        spent_cost_micros=row.spent_cost_micros,
        items=[
            BatchQueueItemResponse(
                id=it.id,
                queue_id=it.queue_id,
                video_id=it.video_id,
                source_url=it.source_url,
                position=it.position,
                status=it.status,
                attempt_count=it.attempt_count,
                next_retry_at=it.next_retry_at,
                estimated_cost_micros=it.estimated_cost_micros,
                actual_cost_micros=it.actual_cost_micros,
                last_error=it.last_error,
            )
            for it in sorted(row.items, key=lambda x: x.position)
        ],
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _require_pace_if_car_m4a(request: Request, pipeline_stages: list[str] | tuple[str, ...]) -> None:
    if "car_m4a" not in pipeline_stages:
        return
    scopes: set[str] | None = getattr(request.state, "auth_scopes", None)
    if scopes is None or "admin" in scopes or "*" in scopes or "pace" in scopes:
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="API token missing required scope(s): pace (needed for car_m4a queue stage).",
    )


async def _load_queue(session: AsyncSession, queue_id: str) -> BatchQueue:
    row = await session.scalar(
        select(BatchQueue)
        .options(selectinload(BatchQueue.items))
        .where(BatchQueue.id == queue_id)
    )
    if row is None:
        raise HTTPException(status_code=404, detail=f"Batch queue '{queue_id}' not found.")
    return row


@router.post("", response_model=BatchQueueResponse, status_code=status.HTTP_201_CREATED)
async def create_batch_queue(
    payload: BatchQueueCreateRequest,
    request: Request,
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> BatchQueueResponse:
    _require_pace_if_car_m4a(request, payload.pipeline_stages)
    resolved_urls = [u.strip() for u in payload.urls if u.strip()]
    if (
        not resolved_urls
        and payload.source_url
        and payload.source_type in {"playlist", "channel"}
    ):
        gs = await session.get(GlobalSettings, "default")
        bq_defaults = (gs.settings_json or {}).get("batch_queue", {}) if gs else {}
        max_items = int(bq_defaults.get("max_items_per_playlist", 25))
        ytdlp = YtDlpWrapper()
        try:
            resolved_urls = await ytdlp.expand_playlist(payload.source_url, max_items=max_items)
        except Exception as exc:  # noqa: BLE001
            # Single watch/status URL submitted under playlist/channel stays usable as a 1-item queue.
            try:
                resolved_urls = [parse_source_url(payload.source_url).canonical_url]
            except ValueError:
                raise HTTPException(
                    status_code=502,
                    detail=f"Failed to expand playlist/channel URL: {exc}",
                ) from exc

    if payload.preset_id:
        preset_row = await session.get(ChannelPreset, payload.preset_id)
        if preset_row is None:
            raise HTTPException(
                status_code=422,
                detail=f"Channel preset '{payload.preset_id}' not found.",
            )

    queue = BatchQueue(
        name=payload.name,
        source_type=payload.source_type,
        source_url=payload.source_url,
        preset_id=payload.preset_id,
        pipeline_stages_json=list(payload.pipeline_stages),
        status="running" if resolved_urls else "queued",
        concurrency=payload.concurrency,
        max_item_cost_micros=payload.max_item_cost_micros,
        max_total_cost_micros=payload.max_total_cost_micros,
        spent_cost_micros=0,
    )
    session.add(queue)
    await session.flush()

    for pos, url in enumerate(resolved_urls):
        session.add(
            BatchQueueItem(
                queue_id=queue.id,
                source_url=url,
                position=pos,
                status="pending",
            )
        )
    await session.commit()

    worker = getattr(request.app.state, "queue_worker", None)
    if worker is not None and resolved_urls and settings.kural_auto_queue_worker:
        worker.notify(queue.id)

    loaded = await _load_queue(session, queue.id)
    return _queue_dto(loaded)


@router.get("", response_model=list[BatchQueueResponse])
async def list_batch_queues(
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> list[BatchQueueResponse]:
    rows = list(
        (
            await session.scalars(
                select(BatchQueue)
                .options(selectinload(BatchQueue.items))
                .order_by(BatchQueue.created_at.desc())
            )
        ).all()
    )
    return [_queue_dto(r) for r in rows]


@router.get("/{queue_id}", response_model=BatchQueueResponse)
async def get_batch_queue(
    queue_id: str,
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> BatchQueueResponse:
    row = await _load_queue(session, queue_id)
    return _queue_dto(row)


@router.post("/{queue_id}/pause", response_model=BatchQueueResponse)
async def pause_batch_queue(
    queue_id: str,
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
) -> BatchQueueResponse:
    row = await _load_queue(session, queue_id)
    if row.status in {"completed", "cancelled"}:
        raise HTTPException(status_code=409, detail=f"Cannot pause queue in status '{row.status}'.")
    row.status = "paused"
    await session.commit()
    return _queue_dto(await _load_queue(session, queue_id))


@router.post("/{queue_id}/resume", response_model=BatchQueueResponse)
async def resume_batch_queue(
    queue_id: str,
    request: Request,
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> BatchQueueResponse:
    row = await _load_queue(session, queue_id)
    if row.status not in {"paused", "queued"}:
        raise HTTPException(status_code=409, detail=f"Cannot resume queue in status '{row.status}'.")
    _require_pace_if_car_m4a(request, list(row.pipeline_stages_json or []))
    row.status = "running"
    await session.commit()
    worker = getattr(request.app.state, "queue_worker", None)
    if worker is not None and settings.kural_auto_queue_worker:
        worker.notify(queue_id)
    return _queue_dto(await _load_queue(session, queue_id))


@router.post("/{queue_id}/retry-failed", response_model=BatchQueueResponse)
async def retry_failed_batch_queue(
    queue_id: str,
    request: Request,
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> BatchQueueResponse:
    row = await _load_queue(session, queue_id)
    if row.status == "cancelled":
        raise HTTPException(status_code=409, detail="Cannot retry items on a cancelled queue.")
    _require_pace_if_car_m4a(request, list(row.pipeline_stages_json or []))
    retried = 0
    for item in row.items:
        if item.status in {"failed", "skipped_budget"}:
            item.status = "pending"
            item.attempt_count = 0
            item.next_retry_at = None
            item.last_error = None
            retried += 1
    if retried == 0:
        raise HTTPException(
            status_code=409,
            detail="No failed or budget-skipped items to retry in this queue.",
        )
    row.status = "running"
    await session.commit()
    worker = getattr(request.app.state, "queue_worker", None)
    if worker is not None and settings.kural_auto_queue_worker:
        worker.notify(queue_id)
    return _queue_dto(await _load_queue(session, queue_id))


@router.post("/{queue_id}/cancel", response_model=BatchQueueResponse)
async def cancel_batch_queue(
    queue_id: str,
    request: Request,
    _user: User = Depends(require_scope("ingest")),
    session: AsyncSession = Depends(get_db_session),
) -> BatchQueueResponse:
    row = await _load_queue(session, queue_id)
    row.status = "cancelled"
    for item in row.items:
        if item.status in {"pending", "running"}:
            item.status = "cancelled"
    await session.commit()
    worker = getattr(request.app.state, "queue_worker", None)
    if worker is not None:
        worker.cancel(queue_id)
    return _queue_dto(await _load_queue(session, queue_id))
