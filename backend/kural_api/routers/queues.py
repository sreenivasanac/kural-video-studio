"""Batch queues CRUD + pause / resume / cancel lifecycle router."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from kural_api.deps import get_current_user, get_db_session
from kural_api.schemas import BatchQueueCreateRequest, BatchQueueItemResponse, BatchQueueResponse
from kural_core.models import BatchQueue, BatchQueueItem, User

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
    _user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> BatchQueueResponse:
    queue = BatchQueue(
        name=payload.name,
        source_type=payload.source_type,
        source_url=payload.source_url,
        preset_id=payload.preset_id,
        pipeline_stages_json=list(payload.pipeline_stages),
        status="running" if payload.urls else "queued",
        concurrency=payload.concurrency,
        max_item_cost_micros=payload.max_item_cost_micros,
        max_total_cost_micros=payload.max_total_cost_micros,
        spent_cost_micros=0,
    )
    session.add(queue)
    await session.flush()

    for pos, url in enumerate(payload.urls):
        session.add(
            BatchQueueItem(
                queue_id=queue.id,
                source_url=url.strip(),
                position=pos,
                status="pending",
            )
        )
    await session.commit()
    loaded = await _load_queue(session, queue.id)
    return _queue_dto(loaded)


@router.get("", response_model=list[BatchQueueResponse])
async def list_batch_queues(
    _user: User = Depends(get_current_user),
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
    _user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> BatchQueueResponse:
    row = await _load_queue(session, queue_id)
    return _queue_dto(row)


@router.post("/{queue_id}/pause", response_model=BatchQueueResponse)
async def pause_batch_queue(
    queue_id: str,
    _user: User = Depends(get_current_user),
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
    _user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> BatchQueueResponse:
    row = await _load_queue(session, queue_id)
    if row.status not in {"paused", "queued"}:
        raise HTTPException(status_code=409, detail=f"Cannot resume queue in status '{row.status}'.")
    row.status = "running"
    await session.commit()
    return _queue_dto(await _load_queue(session, queue_id))


@router.post("/{queue_id}/cancel", response_model=BatchQueueResponse)
async def cancel_batch_queue(
    queue_id: str,
    _user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> BatchQueueResponse:
    row = await _load_queue(session, queue_id)
    row.status = "cancelled"
    for item in row.items:
        if item.status == "pending":
            item.status = "cancelled"
    await session.commit()
    return _queue_dto(await _load_queue(session, queue_id))
