"""Room for media files: what may be deleted to make space, and what never is.

Uploads exist nowhere else, pinned episodes are in someone's podcast app, and a running job is using
its files. Everything else can be fetched or rendered again, so the longest unused goes first.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from lucid_core import media
from lucid_core.config import get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError
from lucid_core.models import ACTIVE, Job, MediaArtifact, Video

GB = 1024**3
PINNED_WARN_SHARE = 0.8
FULL = "Storage full. Unpin episodes or delete old uploads."


def _evictable(session: Session, user_id: str | None = None) -> list[MediaArtifact]:
    """Longest unused first. One person's, or everybody's when the server itself needs room."""
    busy = select(Job.video_id).where(Job.status.in_(ACTIVE))
    query = (
        select(MediaArtifact)
        .join(Video, Video.id == MediaArtifact.video_id)
        .where(
            MediaArtifact.origin.in_(("rendered", "fetched")),
            MediaArtifact.pinned.is_(False),
            MediaArtifact.video_id.not_in(busy),
            (MediaArtifact.origin == "rendered") | Video.source_url.is_not(None),
        )
        .order_by(MediaArtifact.last_accessed_at, MediaArtifact.created_at)
    )
    if user_id is not None:
        query = query.where(MediaArtifact.user_id == user_id)
    return list(session.scalars(query))


def _used(session: Session) -> int:
    return sum(session.scalars(select(MediaArtifact.size_bytes)))


def _keep_promised(session: Session) -> int:
    """Bytes that accepted jobs will add to the files that stay."""
    kept = select(func.coalesce(func.sum(Job.reserved_keep_bytes), 0)).where(Job.status.in_(ACTIVE))
    return int(session.scalar(kept) or 0)


def _free() -> int:
    folder = get_settings().media_dir
    folder.mkdir(parents=True, exist_ok=True)
    return shutil.disk_usage(folder).free


def delete_files(files: list[str]) -> None:
    """Call after the transaction that removed their rows, so a rollback never loses a file."""
    root = get_settings().media_dir
    for file in files:
        (root / file).unlink(missing_ok=True)


def make_room(session: Session, keep_bytes: int, work_bytes: int) -> list[str]:
    """Drop rows until `keep_bytes` more fit under the cap and `work_bytes` fit on the disk, beside
    everything already promised. Returns the files to delete once this transaction is saved.
    A finished file is on the disk by now, so for one only what is still to come counts as work."""
    settings = get_settings()
    over = 0
    if keep_bytes > 0:
        cap = int(settings.media_cache_max_gb * GB)
        over = _used(session) + _keep_promised(session) + keep_bytes - cap
    floor = int(settings.disk_free_floor_gb * GB)
    short = floor + media.space_promised(session) + work_bytes - _free()
    files = []
    for row in _evictable(session):
        if over <= 0 and short <= 0:
            break
        session.delete(row)
        files.append(row.file_path)
        over -= row.size_bytes
        short -= row.size_bytes
    if over > 0 or short > 0:
        raise LucidError(507, "storage_full", FULL)
    return files


def reserve(session: Session, job: Job, keep_bytes: int, work_bytes: int) -> list[str]:
    """Hold this much for a job in place of what it held before. Its own video's files stay: they are
    in use. Returns the files to delete once this transaction is saved."""
    job.reserved_keep_bytes = job.reserved_disk_bytes = 0
    session.flush()
    if not keep_bytes and not work_bytes:
        return []  # a job that writes nothing may run on a full disk
    files = make_room(session, keep_bytes, work_bytes)
    job.reserved_keep_bytes, job.reserved_disk_bytes = max(0, keep_bytes), max(0, work_bytes)
    return files


def check_floor() -> None:
    """For a running step: sizes are estimates, and other programs fill the disk too."""
    if _free() < int(get_settings().disk_free_floor_gb * GB):
        raise LucidError(507, "storage_full", FULL)


def evict_if_needed() -> None:
    """Get back under the cap and above the free-space floor, as far as that is allowed."""
    settings = get_settings()
    with write_session() as session:
        over = _used(session) - int(settings.media_cache_max_gb * GB)
        short = int(settings.disk_free_floor_gb * GB) - _free()
        files = []
        for row in _evictable(session):
            if over <= 0 and short <= 0:
                break
            session.delete(row)
            files.append(row.file_path)
            over -= row.size_bytes
            short -= row.size_bytes
    delete_files(files)


def purge(user_id: str) -> None:
    """Delete everything of one person's that can be fetched or rendered again."""
    with write_session() as session:
        rows = _evictable(session, user_id)
        for row in rows:
            session.delete(row)
    delete_files([row.file_path for row in rows])


def scratch_folder(job_id: str) -> Path:
    return get_settings().media_dir / "scratch" / job_id


def clear_scratch() -> None:
    """Remove what renders left behind when the worker was killed."""
    root = get_settings().media_dir / "scratch"
    if not root.is_dir():
        return
    with read_session() as session:
        running = set(session.scalars(select(Job.id).where(Job.status == "running")))
    for folder in root.iterdir():
        if folder.name not in running:
            shutil.rmtree(folder, ignore_errors=True)


def stats(session: Session, user_id: str) -> dict[str, Any]:
    """The space is shared by everyone on the server; the files listed and counted are one person's."""
    settings = get_settings()
    rows = session.execute(
        select(MediaArtifact, Video)
        .join(Video, Video.id == MediaArtifact.video_id)
        .where(MediaArtifact.user_id == user_id)
    ).all()
    evictable = {row.id for row in _evictable(session, user_id)}
    uploads = [a for a, _ in rows if a.origin == "upload"]
    pinned = [(a, v) for a, v in rows if a.pinned and a.origin != "upload"]
    size = lambda found: sum(a.size_bytes for a in found)  # noqa: E731
    cap = int(settings.media_cache_max_gb * GB)
    protected = size(uploads) + size(a for a, _ in pinned)
    return {
        "used_bytes": _used(session),
        "max_bytes": cap,
        "upload_bytes": size(uploads),
        "pinned_bytes": size(a for a, _ in pinned),
        "evictable_bytes": size(a for a, _ in rows if a.id in evictable),
        "disk_free_bytes": _free(),
        "disk_floor_bytes": int(settings.disk_free_floor_gb * GB),
        "pinned_warn": protected > cap * PINNED_WARN_SHARE,
        "artifact_count": len(rows),
        "upload_count": len(uploads),
        "pinned_count": len(pinned),
        "pinned": [
            {
                "id": a.id,
                "title": v.title,
                "native_lang": v.native_lang,
                "size_bytes": a.size_bytes,
            }
            for a, v in sorted(pinned, key=lambda pair: -pair[0].size_bytes)
        ],
    }
