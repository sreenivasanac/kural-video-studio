"""The homepage's three talks: saved excerpts plus comments fetched live (never committed)."""

from __future__ import annotations

import json
import logging
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from lucid_api.schemas import Comments, Insights, Lang, Segment, Summary, Waveform
from lucid_core import youtube
from lucid_core.config import get_settings
from lucid_core.errors import LucidError, not_found

log = logging.getLogger("lucid.showcase")
router = APIRouter(prefix="/api/showcase", tags=["showcase"])
DATA = Path(__file__).resolve().parents[1] / "showcase_data.json"
RETRY_SEC = 600
_failed_at: dict[str, float] = {}


class Clip(BaseModel):
    src: str
    duration_ms: int


class PaceSample(BaseModel):
    start_sec: int
    end_sec: int
    original: Clip
    paced: Clip


class DubSample(BaseModel):
    clip: Clip
    voice: str


class ShowcaseTranscript(BaseModel):
    start_sec: int
    end_sec: int
    segments: list[Segment]
    scripts: dict[str, list[str]]


class Provenance(BaseModel):
    """Where one part came from: a model call, or `source` for something Lucid measured itself."""

    step: str
    provider: str | None = None
    model: str | None = None
    generated_at: str | None = None
    cost_micro_usd: int | None = None
    source: str | None = None


class ShowcaseVideo(BaseModel):
    video_id: str
    label: str
    speaker: str
    language: str
    duration_sec: int
    native_lang: Lang | None
    waveform: Waveform
    summary: Summary
    insights: dict[str, Insights]
    transcript: ShowcaseTranscript
    pace: PaceSample | None = None
    dub: DubSample | None = None
    provenance: list[Provenance]


@lru_cache
def showcase_data() -> list[dict[str, Any]]:
    return json.loads(DATA.read_text())["videos"]


@router.get("")
def showcase() -> list[ShowcaseVideo]:
    return [ShowcaseVideo.model_validate(video) for video in showcase_data()]


@router.get("/{video_id}/comments")
def showcase_comments(video_id: str) -> Comments:
    """Public, so it only ever fetches the three showcase talks, and backs off after a failure."""
    if video_id not in {video["video_id"] for video in showcase_data()}:
        raise not_found("Video")
    key = get_settings().provider_keys.get("youtube")
    if not key:
        return Comments(
            status="missing_key", message="Live comments need a YouTube key on this server."
        )
    failed = Comments(status="failed", message="YouTube comments aren't loading right now.")
    if time.monotonic() - _failed_at.get(video_id, float("-inf")) < RETRY_SEC:
        return failed
    try:
        cache = youtube.load_comments(video_id, key)
    except LucidError as error:
        log.warning("Showcase comments failed: %s", error.code)
        _failed_at[video_id] = time.monotonic()
        return failed
    if cache is None or cache.disabled or not cache.comments:
        return Comments(status="disabled", message="Comments are turned off for this video.")
    return Comments(status="ok", comments=cache.comments[:20], tldr=cache.tldr)
