"""Durable job queue in SQLite: claims with leases, progress events, and settling costs."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, literal_column, select, update
from sqlalchemy.orm import Session

from lucid_core import budget, media
from lucid_core.config import get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError
from lucid_core.models import (
    ACTIVE,
    Job,
    JobEvent,
    Transcript,
    UsageLedger,
    Video,
    WorkerHeartbeat,
    now,
)

MAX_ATTEMPTS = 3
READING = ("ingest", "transcribe")  # cost money and decide whether the video is ready
MEDIA = ("pace_map", "pace_mp4", "car_m4a")  # free, and leave the video's status alone


class LostLease(Exception):  # noqa: N818
    """Another worker took this job over; stop without touching it."""


class Cancelled(Exception):  # noqa: N818
    pass


class Interrupted(Exception):  # noqa: N818
    """The worker is being stopped; the job goes back in the queue."""


def job_payload(job: Job) -> dict[str, Any]:
    return {
        "job_id": job.id,
        "video_id": job.video_id,
        "kind": job.kind,
        "status": job.status,
        "progress": job.progress_pct,
        "label": job.stage_label,
        "eta_sec": job.eta_sec,
        "error_code": job.error_code,
        "error_message": job.error_message,
    }


def add_event(session: Session, job: Job) -> None:
    session.add(JobEvent(user_id=job.user_id, job_id=job.id, payload=job_payload(job)))


def _check_free(session: Session, video_id: str, kinds: tuple[str, ...]) -> None:
    busy = session.scalar(
        select(Job).where(Job.video_id == video_id, Job.status.in_(ACTIVE), Job.kind.in_(kinds))
    )
    if busy:
        raise LucidError(409, "busy", "Lucid is already working on this video.", job_id=busy.id)


def newest(session: Session, video_id: str, kinds: tuple[str, ...]) -> Job | None:
    """The clock only counts whole seconds, and a retry can follow within one, so rows made in the
    same second are told apart by their order in the table."""
    return session.scalar(
        select(Job)
        .where(Job.video_id == video_id, Job.kind.in_(kinds))
        .order_by(Job.created_at.desc(), literal_column("jobs.rowid").desc())
        .limit(1)
    )


def enqueue_media(session: Session, video: Video, kind: str, params: dict[str, Any]) -> Job:
    """Queue free work on the video's sound or picture. The caller reserves the space it needs."""
    _check_free(session, video.id, (kind,))
    job = Job(user_id=video.user_id, video_id=video.id, kind=kind, params=params)
    session.add(job)
    session.flush()
    add_event(session, job)
    return job


def enqueue(
    session: Session,
    video: Video,
    kind: str,
    params: dict[str, Any],
    provider: str,
    estimate: int,
    confirmed_max: int | None,
) -> Job:
    """Queue work and reserve its cost in the same transaction."""
    _check_free(session, video.id, READING)
    job = Job(
        user_id=video.user_id,
        video_id=video.id,
        kind=kind,
        params=params,
        estimated_micro_usd=estimate,
    )
    session.add(job)
    session.flush()
    budget.reserve(
        session, video.user_id, kind, provider, estimate, confirmed_max=confirmed_max, job_id=job.id
    )
    video.status, video.error_code, video.error_message = "queued", None, None
    add_event(session, job)
    return job


def _still_to_pay(session: Session, job: Job) -> int:
    """The estimate, minus the part of the transcript a retry can pick up without paying again.

    Money already spent doesn't count by itself: a transcription that failed starts from nothing."""
    transcript, state = session.get(Transcript, job.video_id), job.provider_state or {}
    if (transcript and transcript.job_id == job.id) or state.get("started"):
        kept = 1.0
    else:
        kept = len(state.get("windows", ())) / state.get("of", 1)
    reading = job.params.get("reading_micro_usd", job.estimated_micro_usd)
    return job.estimated_micro_usd - int(max(0, job.estimated_micro_usd - reading) * kept)


def reads_link(session: Session, job: Job) -> bool:
    """Whether trying this job again opens the YouTube link, not only what is already here."""
    video, transcript = session.get_one(Video, job.video_id), session.get(Transcript, job.video_id)
    done = transcript is not None and transcript.job_id == job.id
    if video.platform != "youtube" or done or (job.provider_state or {}).get("started"):
        return False
    saved = media.source_artifact(session, video.id)
    return "gemini-url" in job.params["engines"] or saved is None


def requeue(session: Session, job: Job, confirmed_max: int | None) -> None:
    """Try a failed job again. Steps it already paid for are kept, so only the rest is reserved."""
    if job.status not in ("failed", "cancelled"):
        raise LucidError(409, "not_retryable", "Only a stopped job can be retried.")
    video = session.get_one(Video, job.video_id)
    _check_free(session, video.id, READING)
    budget.reserve(
        session,
        job.user_id,
        "retry",
        job.kind,
        _still_to_pay(session, job),
        confirmed_max=confirmed_max,
        job_id=job.id,
    )
    job.status, job.attempt, job.cancel_requested = "queued", 0, False
    job.error_code = job.error_message = None
    job.progress_pct, job.stage_label = 0, "Waiting to start"
    video.status, video.error_code, video.error_message = "queued", None, None
    add_event(session, job)


def claim(worker_id: str, kinds: tuple[str, ...] = READING + MEDIA) -> Job | None:
    """Take the oldest waiting job of these kinds, or one whose worker stopped renewing its lease."""
    with write_session() as session:
        job = session.scalar(
            select(Job)
            .where(
                Job.kind.in_(kinds),
                (Job.status == "queued")
                | ((Job.status == "running") & (Job.lease_expires_at < now())),
            )
            .order_by(Job.created_at)
            .limit(1)
        )
        if job is None:
            return None
        job.attempt += 1
        if job.attempt > MAX_ATTEMPTS:
            _finish(
                session,
                job,
                "failed",
                "crashed",
                "Lucid kept stopping on this video. Try again later.",
            )
            return None
        job.status, job.claimed_by = "running", worker_id
        job.lease_expires_at = now() + get_settings().job_lease_sec
        if job.kind in READING:
            session.get_one(Video, job.video_id).status = "working"
        add_event(session, job)
        return job


def renew(job_id: str, worker_id: str) -> None:
    with write_session() as session:
        renewed = session.execute(
            update(Job)
            .where(Job.id == job_id, Job.claimed_by == worker_id, Job.status == "running")
            .values(lease_expires_at=now() + get_settings().job_lease_sec)
        )
    if not renewed.rowcount:
        raise LostLease


def own(session: Session, job_id: str, worker_id: str) -> Job:
    job = session.get(Job, job_id)
    if job is None or job.claimed_by != worker_id or job.status != "running":
        raise LostLease
    return job


def hand_back(job_id: str, worker_id: str) -> None:
    """Put a job back in the queue because the worker is stopping. That isn't a failed attempt."""
    with write_session() as session:
        job = own(session, job_id, worker_id)
        job.status, job.claimed_by, job.lease_expires_at = "queued", None, None
        job.attempt -= 1
        job.progress_pct, job.stage_label, job.eta_sec = 0, "Waiting to start", None
        add_event(session, job)


def set_progress(
    job_id: str, worker_id: str, percent: int, label: str, eta_sec: int | None = None
) -> None:
    with write_session() as session:
        job = own(session, job_id, worker_id)
        if job.cancel_requested:
            raise Cancelled
        if (job.progress_pct, job.stage_label, job.eta_sec) == (percent, label, eta_sec):
            return
        job.progress_pct, job.stage_label, job.eta_sec = percent, label, eta_sec
        add_event(session, job)


def add_charge(job_id: str, worker_id: str, micro: int) -> None:
    with write_session() as session:
        own(session, job_id, worker_id).actual_micro_usd += micro


def _unsettled(session: Session, job: Job) -> int:
    """What this run has spent. Earlier runs of the same job are settled already."""
    settled = session.scalar(
        select(func.coalesce(func.sum(UsageLedger.actual_micro_usd), 0)).where(
            UsageLedger.job_id == job.id, UsageLedger.status == "settled"
        )
    )
    return job.actual_micro_usd - int(settled or 0)


def room(job_id: str) -> int:
    """How much of the running job's reservation is left."""
    with read_session() as session:
        held = session.scalar(
            select(func.coalesce(func.sum(UsageLedger.estimated_micro_usd), 0)).where(
                UsageLedger.job_id == job_id, UsageLedger.status == "reserved"
            )
        )
        return int(held or 0) - _unsettled(session, session.get_one(Job, job_id))


def save_checkpoint(
    job_id: str, worker_id: str, provider_job_id: str | None, state: dict[str, Any]
) -> None:
    with write_session() as session:
        job = own(session, job_id, worker_id)
        job.provider_job_id, job.provider_state = provider_job_id, state


def _finish(
    session: Session, job: Job, status: str, code: str | None = None, message: str | None = None
) -> None:
    """Close the job and settle its reservation at what it really cost."""
    job.status, job.lease_expires_at, job.claimed_by = status, None, None
    job.error_code, job.error_message, job.eta_sec = code, message, None
    job.reserved_keep_bytes = job.reserved_disk_bytes = 0
    if status == "done":
        job.progress_pct, job.stage_label = 100, "Ready"
    if job.kind in MEDIA:
        add_event(session, job)
        return
    video = session.get_one(Video, job.video_id)
    # With a transcript the page is useful even if the key ideas failed; those can be asked for again.
    video.status = "ready" if session.get(Transcript, video.id) else "failed"
    video.error_code, video.error_message = code, message

    spent = _unsettled(session, job)
    session.execute(
        update(UsageLedger)
        .where(UsageLedger.job_id == job.id, UsageLedger.status == "reserved")
        .values(status="settled" if spent else "released", actual_micro_usd=spent)
    )
    add_event(session, job)


def overview_written(video_id: str) -> None:
    """Someone asked for the overview that a failed job still owed, so nothing is left to retry.
    A job that failed earlier, before its own transcript, stays failed."""
    with write_session() as session:
        job = newest(session, video_id, READING)
        transcript = session.get(Transcript, video_id)
        if job and job.status == "failed" and transcript and transcript.job_id == job.id:
            _finish(session, job, "done")


def finish(
    job_id: str, worker_id: str, status: str, code: str | None = None, message: str | None = None
) -> None:
    with write_session() as session:
        _finish(session, own(session, job_id, worker_id), status, code, message)


CANCELLED = ("cancelled", "cancelled", "You stopped this.")


def cancel(session: Session, job: Job) -> None:
    """A waiting job stops now; a running one stops at its next step."""
    if job.status == "queued":
        _finish(session, job, *CANCELLED)
    elif job.status == "running":
        job.cancel_requested = True


def heartbeat(worker_id: str) -> None:
    with write_session() as session:
        session.merge(WorkerHeartbeat(worker_id=worker_id, at=now()))


def worker_alive() -> bool:
    with read_session() as session:
        latest = session.scalar(select(func.max(WorkerHeartbeat.at)))
    return latest is not None and latest > now() - 60
