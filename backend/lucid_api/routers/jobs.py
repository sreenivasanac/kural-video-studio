"""Job status, stop, retry, and the live event stream."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Header, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from lucid_api.routers.videos import ConfirmedMax, refresh_source
from lucid_api.schemas import JobOut
from lucid_api.security import CurrentUser
from lucid_core import jobs, renders
from lucid_core.config import get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import not_found
from lucid_core.models import Job, JobEvent, Video

router = APIRouter(prefix="/api", tags=["jobs"])
POLL_SEC = 1.0


class RetryIn(BaseModel):
    confirmed_max_micro_usd: ConfirmedMax = None


def _own(session: Session, job_id: str, user_id: str) -> Job:
    job = session.get(Job, job_id)
    if job is None or job.user_id != user_id:
        raise not_found("Job")
    return job


@router.get("/jobs")
def list_jobs(user: CurrentUser) -> list[JobOut]:
    with read_session() as session:
        rows = session.scalars(
            select(Job).where(Job.user_id == user.id).order_by(Job.created_at.desc()).limit(50)
        ).all()
    return [JobOut(**jobs.job_payload(row)) for row in rows]


@router.get("/jobs/{job_id}")
def get_job(job_id: str, user: CurrentUser) -> JobOut:
    with read_session() as session:
        return JobOut(**jobs.job_payload(_own(session, job_id, user.id)))


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, user: CurrentUser) -> JobOut:
    with write_session() as session:
        job = _own(session, job_id, user.id)
        jobs.cancel(session, job)
    return JobOut(**jobs.job_payload(job))


@router.post("/jobs/{job_id}/retry", status_code=202)
def retry_job(job_id: str, body: RetryIn, user: CurrentUser) -> JobOut:
    with read_session() as session:
        job = _own(session, job_id, user.id)
        video = session.get_one(Video, job.video_id)
        if job.kind in jobs.MEDIA:
            # Nothing was paid for, so it starts afresh with the settings the video has now.
            return JobOut(**jobs.job_payload(renders.start(video.id, job.kind)))
        reads_link = jobs.reads_link(session, job)
    if reads_link:
        refresh_source(video)
    with write_session() as session:
        job = _own(session, job_id, user.id)
        jobs.requeue(session, job, body.confirmed_max_micro_usd)
    return JobOut(**jobs.job_payload(job))


def _message(event_id: int, payload: dict[str, object]) -> str:
    return f"id: {event_id}\nevent: job\ndata: {json.dumps(payload)}\n\n"


def _snapshot(user_id: str) -> tuple[int, list[str]]:
    """Where the stream starts, plus the jobs running right now, for a page that just opened."""
    with read_session() as session:
        last = session.scalar(select(func.max(JobEvent.id)).where(JobEvent.user_id == user_id)) or 0
        active = session.scalars(
            select(Job).where(Job.user_id == user_id, Job.status.in_(jobs.ACTIVE))
        ).all()
    return last, [_message(last, jobs.job_payload(job)) for job in active]


def _events_after(user_id: str, last_id: int) -> list[JobEvent]:
    with read_session() as session:
        return list(
            session.scalars(
                select(JobEvent)
                .where(JobEvent.user_id == user_id, JobEvent.id > last_id)
                .order_by(JobEvent.id)
                .limit(200)
            )
        )


async def event_messages(user_id: str, last_event_id: str | None) -> AsyncIterator[str]:
    if last_event_id and last_event_id.isdigit():
        last = int(last_event_id)  # a reconnecting browser gets everything it missed
    else:
        last, messages = await run_in_threadpool(_snapshot, user_id)
        for message in messages:
            yield message
    yield ": connected\n\n"
    quiet_since = time.monotonic()
    while True:
        for event in await run_in_threadpool(_events_after, user_id, last):
            last, quiet_since = event.id, time.monotonic()
            yield _message(event.id, event.payload)
        if time.monotonic() - quiet_since >= get_settings().sse_heartbeat_sec:
            quiet_since = time.monotonic()
            yield ": ping\n\n"
        await asyncio.sleep(POLL_SEC)


@router.get("/events/stream", response_class=StreamingResponse)
async def events(
    request: Request, user: CurrentUser, last_event_id: Annotated[str | None, Header()] = None
) -> StreamingResponse:
    return StreamingResponse(
        event_messages(user.id, last_event_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )
