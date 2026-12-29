"""The homepage's three talks: saved excerpts plus comments fetched live (never committed)."""

from __future__ import annotations

import json
import logging
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from lucid_api.routers.videos import pick_model
from lucid_api.schemas import Comments, Insights, Lang, Segment, Summary, Waveform
from lucid_core import analysis, budget, youtube
from lucid_core.config import get_settings
from lucid_core.db import read_session
from lucid_core.errors import LucidError, not_found
from lucid_core.llm import estimate
from lucid_core.models import User

log = logging.getLogger("lucid.showcase")
router = APIRouter(prefix="/api/showcase", tags=["showcase"])
DATA = Path(__file__).resolve().parents[1] / "showcase_data.json"
RETRY_SEC = 600
_failed_at: dict[str, float] = {}
_writing = threading.Lock()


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
    if cache is None or cache.disabled:
        return Comments(status="disabled", message="Comments are turned off for this video.")
    if not cache.comments:
        return Comments(status="empty", message="No comments yet.")
    return Comments(status="ok", comments=cache.comments[:20], tldr=cache.tldr or _tldr(video_id))


def _tldr(video_id: str) -> str | None:
    """Written once for each fetch of the comments (monthly), on the owner's budget, so visitors
    can't run up a bill. The comments still show when it can't be written."""
    with _writing:
        cache = youtube.cached_comments(video_id)
        if cache is None or cache.tldr:
            return cache.tldr if cache else None
        failed = f"tldr:{video_id}"
        if time.monotonic() - _failed_at.get(failed, float("-inf")) < RETRY_SEC:
            return None
        with read_session() as session:
            owner = session.scalar(select(User.id).order_by(User.created_at).limit(1))
        if owner is None:
            return None
        try:
            model = pick_model(owner, None)
            prompt = analysis.SYSTEM + analysis.comments_prompt(cache.comments)
            cost = estimate(model, prompt, analysis.COMMENT_TOKENS)
            with budget.paid(owner, "showcase", model.provider, cost) as meter:
                return analysis.comments_tldr(owner, model, cache, meter)[0]
        except LucidError as error:
            log.warning("Showcase comments summary failed: %s", error.code)
            _failed_at[failed] = time.monotonic()
            return None
