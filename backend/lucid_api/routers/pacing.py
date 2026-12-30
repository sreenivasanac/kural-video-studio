"""Pacing a talk: finding its pauses, rendering it, and listening to the result."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Body
from pydantic import BaseModel, Field
from sqlalchemy import select

from lucid_api.routers.videos import get_video, load_video, own_video
from lucid_api.schemas import JobOut, Lang, Overrides, Rendered, TimeMap, VideoOut
from lucid_api.security import CurrentUser
from lucid_core import jobs, media, renders
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError, not_found
from lucid_core.models import MediaArtifact, Transcript, Video
from lucid_core.settings_resolver import CHAPTER_FIELDS
from lucid_pacing.config import PacingChange
from lucid_pacing.planner import covers, map_chapters, to_output

router = APIRouter(prefix="/api", tags=["pacing"])


class RenderIn(BaseModel):
    kind: Literal["pace_mp4", "car_m4a"]
    overrides: PacingChange | None = Field(None, description="For this file only")


class PinIn(BaseModel):
    pinned: bool = Field(description="Keep the episode, and list it in the podcast feed")


class Moment(BaseModel):
    start: float = Field(description="Seconds in the paced audio")
    text: str


class EpisodeChapter(BaseModel):
    start: float
    title: str


class CarEpisode(BaseModel):
    id: str
    video_id: str
    title: str
    speaker: str
    native_lang: Lang | None
    duration_ms: int
    size_bytes: int
    pinned: bool
    chapters: list[EpisodeChapter]
    lines: list[Moment]


@router.post("/videos/{video_id}/pace/analyze", status_code=202)
def analyze_pauses(video_id: str, user: CurrentUser) -> JobOut:
    load_video(video_id, user.id)
    return JobOut(**jobs.job_payload(renders.start(video_id, "pace_map")))


@router.post("/videos/{video_id}/pace/render", status_code=202)
def render(video_id: str, body: RenderIn, user: CurrentUser) -> JobOut:
    load_video(video_id, user.id)
    return JobOut(**jobs.job_payload(renders.start(video_id, body.kind, body.overrides)))


@router.patch("/videos/{video_id}/overrides")
def set_overrides(
    video_id: str, user: CurrentUser, body: Annotated[Overrides | None, Body()] = None
) -> VideoOut:
    """Change some settings for this video only. Send null to go back to the channel's or your
    defaults, for one setting or for all of them."""
    with write_session() as session:
        video = own_video(session, video_id, user.id)
        merged = {}
        if body is not None:
            merged = {**(video.overrides_json or {}), **body.model_dump(exclude_unset=True)}
        kept = {name: value for name, value in merged.items() if value not in (None, "")}
        if body is not None and body.model_fields_set & set(CHAPTER_FIELDS):
            renders.check_range(
                kept.get("chapter_start_sec"), kept.get("chapter_end_sec"), video.duration_sec
            )
        video.overrides_json = kept
    return get_video(video_id, user)


def _own_artifact(artifact_id: str, user_id: str) -> MediaArtifact:
    with read_session() as session:
        row = session.get(MediaArtifact, artifact_id)
    if row is None or row.user_id != user_id:
        raise not_found("Media file")
    return row


@router.patch("/artifacts/{artifact_id}")
def pin(artifact_id: str, body: PinIn, user: CurrentUser) -> Rendered:
    if _own_artifact(artifact_id, user.id).kind != "car_m4a":
        raise LucidError(422, "not_an_episode", "Only car audio can be pinned.")
    with write_session() as session:
        row = session.get(MediaArtifact, artifact_id)
        if row is None:
            raise not_found("Media file")
        row.pinned = body.pinned
    return Rendered.model_validate(row, from_attributes=True)


@router.get("/artifacts/{artifact_id}/time-map")
def time_map(artifact_id: str, user: CurrentUser) -> TimeMap:
    """Where each part of the talk is in a rendered file."""
    row = _own_artifact(artifact_id, user.id)
    if not row.time_map_json:
        raise not_found("Time map")
    return TimeMap.model_validate(row.time_map_json)


@router.get("/car/episodes")
def car_episodes(user: CurrentUser) -> list[CarEpisode]:
    """Every car audio file, newest first, with its text at the times it has in the file."""
    with read_session() as session:
        rows = session.execute(
            select(MediaArtifact, Video, Transcript)
            .join(Video, Video.id == MediaArtifact.video_id)
            .outerjoin(Transcript, Transcript.video_id == Video.id)
            .where(MediaArtifact.user_id == user.id, MediaArtifact.kind == "car_m4a")
            .order_by(*media.NEWEST)
        ).all()
    return [_episode(*row) for row in rows]


def _episode(artifact: MediaArtifact, video: Video, transcript: Transcript | None) -> CarEpisode:
    mapping = artifact.time_map_json or {"segments": []}
    spoken = (
        zip(transcript.segments, transcript.scripts["codemix"], strict=True) if transcript else ()
    )
    return CarEpisode(
        id=artifact.id,
        video_id=video.id,
        title=video.title,
        speaker=video.channel,
        native_lang=video.native_lang,
        duration_ms=artifact.duration_ms,
        size_bytes=artifact.size_bytes,
        pinned=artifact.pinned,
        chapters=[
            EpisodeChapter(start=at / 1000, title=name)
            for name, at in map_chapters(mapping, renders.chapters(video.id))
        ],
        lines=[
            Moment(start=to_output(mapping, segment["start"] * 1000) / 1000, text=text)
            for segment, text in spoken
            if covers(mapping, segment["start"] * 1000)
        ],
    )
