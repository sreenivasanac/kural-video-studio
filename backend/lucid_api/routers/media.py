"""Playing saved media, and resumable uploads."""

from __future__ import annotations

import hashlib
import math
import shutil
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from lucid_api.routers.videos import ConfirmedMax, IngestOut, own_video, pick_engine, pick_model
from lucid_api.schemas import Engine
from lucid_api.security import CurrentUser
from lucid_core import cache, jobs, media, pipeline, renders, settings_resolver
from lucid_core.config import get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError, not_found
from lucid_core.models import MediaArtifact, UploadSession, Video, new_id, now

router = APIRouter(prefix="/api", tags=["media"])
MB = 1024**2


@router.head("/artifacts/{artifact_id}/stream", include_in_schema=False)
@router.get("/artifacts/{artifact_id}/stream", response_class=FileResponse)
def stream(artifact_id: str, user: CurrentUser) -> FileResponse:
    """The file with byte ranges, so the player can seek without downloading everything."""
    with read_session() as session:
        row = session.get(MediaArtifact, artifact_id)
    if row is None or row.user_id != user.id:
        raise not_found("Media file")
    media.touch(row)
    headers = {"Cache-Control": "private, max-age=3600"}
    return FileResponse(media.artifact_path(row), media_type=row.mime_type, headers=headers)


# Uploads ----------------------------------------------------------------------------------------


class UploadIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    size: int = Field(gt=0)
    sha256: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")
    video_id: str | None = Field(
        None, description="Attach the file to a video Lucid couldn't fetch"
    )


class UploadOut(BaseModel):
    upload_id: str
    status: Literal["open", "completing", "complete"]
    chunk_size_bytes: int
    expected_size: int
    received_chunks: list[int]
    received_bytes: int
    expires_at: int


class CompleteIn(BaseModel):
    model_id: str | None = None
    engine: Engine = "auto"
    confirmed_max_micro_usd: ConfirmedMax = None
    read: bool = Field(
        False,
        description="For the file of a video already here: read the talk in it, which can cost money. "
        "Otherwise the file is only played and rendered. A new video is always read.",
    )


def _chunk_length(row: UploadSession, index: int) -> int:
    return min(row.chunk_size_bytes, row.expected_size - index * row.chunk_size_bytes)


def _chunk_count(row: UploadSession) -> int:
    return math.ceil(row.expected_size / row.chunk_size_bytes)


def _own(session: Session, upload_id: str, user_id: str) -> UploadSession:
    row = session.get(UploadSession, upload_id)
    if row is None or row.user_id != user_id or row.expires_at <= now():
        raise not_found("Upload")
    return row


def _out(row: UploadSession) -> UploadOut:
    return UploadOut(
        upload_id=row.id,
        status=row.status,
        chunk_size_bytes=row.chunk_size_bytes,
        expected_size=row.expected_size,
        received_chunks=sorted(row.received_chunks),
        received_bytes=sum(_chunk_length(row, n) for n in row.received_chunks),
        expires_at=row.expires_at,
    )


@router.post("/uploads/init", status_code=201)
def upload_init(body: UploadIn, user: CurrentUser) -> UploadOut:
    settings = get_settings()
    if body.size > settings.upload_max_mb * MB:
        raise LucidError(413, "too_large", f"Files can be up to {settings.upload_max_mb} MB.")
    # What can be fetched or rendered again makes way for a file that can't.
    cache.evict_if_needed()
    upload_id = new_id()
    with write_session() as session:  # one at a time, so two uploads can't be promised one space
        # The chunks and the joined file exist together for a moment.
        media.check_disk(body.size * 2 + media.space_promised(session))
        if body.video_id:
            own_video(session, body.video_id, user.id)
        row = UploadSession(
            id=upload_id,
            user_id=user.id,
            original_name=Path(body.name).name,
            server_filename=f"{new_id()}.bin",
            chunk_size_bytes=min(settings.upload_chunk_max_mb, 8) * MB,
            expected_size=body.size,
            sha256=body.sha256,
            received_chunks=[],
            video_id=body.video_id,
            expires_at=now() + settings.upload_ttl_hours * 3600,
        )
        session.add(row)
    pipeline.upload_folder(upload_id).mkdir(parents=True, exist_ok=True)
    return _out(row)


@router.get("/uploads/{upload_id}")
def upload_status(upload_id: str, user: CurrentUser) -> UploadOut:
    with read_session() as session:
        return _out(_own(session, upload_id, user.id))


@router.put("/uploads/{upload_id}/chunk/{index}")
async def upload_chunk(
    upload_id: str, index: int, request: Request, user: CurrentUser
) -> UploadOut:
    """Store one chunk. Sending the same chunk again replaces it, so retries are safe."""

    def load() -> UploadSession:
        with read_session() as session:
            return _own(session, upload_id, user.id)

    row = await run_in_threadpool(load)
    if row.status != "open" or not 0 <= index < _chunk_count(row):
        raise LucidError(409, "bad_chunk", "That part doesn't belong to this upload.")
    expected = _chunk_length(row, index)
    data = bytearray()
    async for piece in request.stream():
        data += piece
        if len(data) > expected:
            raise LucidError(413, "bad_chunk", "That part is larger than expected.")
    if len(data) != expected:
        raise LucidError(422, "bad_chunk", "That part arrived incomplete. Send it again.")
    checksum = request.headers.get("x-chunk-sha256")
    if checksum and checksum != hashlib.sha256(data).hexdigest():
        raise LucidError(422, "bad_chunk", "That part was damaged on the way. Send it again.")
    return await run_in_threadpool(_store_chunk, upload_id, index, bytes(data), user.id)


def _store_chunk(upload_id: str, index: int, data: bytes, user_id: str) -> UploadOut:
    media.check_disk(len(data))
    folder = pipeline.upload_folder(upload_id)
    partial = folder / f"{index}.{new_id()}.tmp"
    partial.write_bytes(data)
    with write_session() as session:
        row = _own(session, upload_id, user_id)
        if row.status != "open":
            partial.unlink()
            raise LucidError(409, "bad_chunk", "That upload is already being finished.")
        partial.replace(folder / str(index))
        row.received_chunks = sorted({*row.received_chunks, index})
    return _out(row)


@router.post("/uploads/{upload_id}/complete", status_code=202)
def upload_complete(upload_id: str, body: CompleteIn, user: CurrentUser) -> IngestOut:
    with write_session() as session:
        row = _own(session, upload_id, user.id)
        if row.status == "completing":
            raise LucidError(409, "busy", "That upload is already being finished.")
        if row.status == "complete":
            raise LucidError(409, "done", "That upload is already finished.")
        if len(row.received_chunks) != _chunk_count(row):
            raise LucidError(409, "incomplete", "Some parts haven't arrived yet.")
        row.status = "completing"
    try:
        result = _finish_upload(row, body, user.id)
    except BaseException:
        # Leave the parts in place: after confirming a cost the same upload can be completed.
        with write_session() as session:
            session.get_one(UploadSession, upload_id).status = "open"
        raise
    shutil.rmtree(pipeline.upload_folder(upload_id), ignore_errors=True)
    return result


def _finish_upload(row: UploadSession, body: CompleteIn, user_id: str) -> IngestOut:
    folder = pipeline.upload_folder(row.id)
    joined = folder / row.server_filename
    joined.unlink(missing_ok=True)  # left behind when the server stopped half-way
    media.check_disk(row.expected_size)
    digest = hashlib.sha256()
    with joined.open("wb") as target:
        for index in range(_chunk_count(row)):
            data = (folder / str(index)).read_bytes()
            digest.update(data)
            target.write(data)
    checksum = digest.hexdigest()
    if row.sha256 and row.sha256 != checksum:
        raise LucidError(422, "bad_checksum", "The file changed while uploading. Upload it again.")
    facts = media.probe(joined)
    duration = facts["duration_ms"] / 1000

    with read_session() as session:
        target_video = own_video(session, row.video_id, user_id) if row.video_id else None
    if target_video and not body.read:
        return _attach(row, target_video, joined, checksum, facts)
    title = target_video.title if target_video else Path(row.original_name).stem
    channel = target_video.channel if target_video else ""
    handle = target_video.channel_handle if target_video else ""
    with read_session() as session:
        overrides = target_video.overrides_json if target_video else {}
        choices = settings_resolver.resolve(session, user_id, channel, handle, overrides)
    model = pick_model(user_id, body.model_id or choices.model_id)
    language = (
        target_video.native_lang
        if target_video and target_video.indic_override
        else pipeline.guess_language(user_id, title, channel, handle)
    )
    params, cost = pipeline.plan_job(
        user_id,
        pick_engine(body.engine, choices),
        "upload",
        duration,
        language is not None,
        model,
        True,
        choices,
    )

    staged = media.prepare_artifact(joined, checksum, facts)
    try:
        with write_session() as session:
            if row.video_id:
                video = own_video(session, row.video_id, user_id)
            else:
                video = Video(user_id=user_id, platform="upload", source_id=row.id, title=title)
                session.add(video)
            video.native_lang, video.indic_mode = language, language is not None
            video.duration_sec = round(duration)
            session.flush()
            provider, agreed = params["engines"][0], body.confirmed_max_micro_usd
            job = jobs.enqueue(session, video, "ingest", params, provider, cost, agreed)
            media.record_artifact(session, user_id, video.id, staged, "upload")
            # The pauses heard in an earlier file don't fit this one.
            video.silence_map = None
            done = session.get_one(UploadSession, row.id)
            done.status = "complete"
    except BaseException:
        staged.target.unlink(missing_ok=True)
        raise
    return IngestOut(video_id=video.id, job_id=job.id, duplicate=False)


def _attach(
    row: UploadSession, video: Video, joined: Path, checksum: str, facts: dict[str, Any]
) -> IngestOut:
    """Only playing and rendering the talk waited for this file, so nothing is paid for, and what was
    read of it, or went wrong with that, stays as it is."""
    staged = media.prepare_artifact(joined, checksum, facts)
    try:
        with write_session() as session:
            video = own_video(session, video.id, video.user_id)
            media.record_artifact(session, video.user_id, video.id, staged, "upload")
            video.silence_map = None
            session.get_one(UploadSession, row.id).status = "complete"
    except BaseException:
        staged.target.unlink(missing_ok=True)
        raise
    job = renders.source_attached(video.id, facts["kind"] == "video")
    return IngestOut(video_id=video.id, job_id=job.id if job else None, duplicate=False)


@router.delete("/uploads/{upload_id}", status_code=204)
def upload_cancel(upload_id: str, user: CurrentUser) -> None:
    with write_session() as session:
        row = _own(session, upload_id, user.id)
        if row.status == "completing":
            raise LucidError(409, "busy", "That upload is already being finished.")
        session.delete(row)
    shutil.rmtree(pipeline.upload_folder(upload_id), ignore_errors=True)
