"""What happens to a video: looking it up, choosing how to read it, and the worker's steps."""

from __future__ import annotations

import logging
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from lucid_core import (
    analysis,
    cache,
    jobs,
    media,
    renders,
    settings_resolver,
    transcribe,
    youtube,
    ytdlp,
)
from lucid_core.budget import Meter
from lucid_core.captions import paragraphs, parse_json3
from lucid_core.config import get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError
from lucid_core.indic import classify, classify_transcript
from lucid_core.keys import available_providers, find_key, require_key
from lucid_core.keyterms import keyterms
from lucid_core.llm import MODELS, Model, find_model
from lucid_core.models import (
    Analysis,
    CommentsCache,
    Job,
    MediaArtifact,
    Transcript,
    UploadSession,
    Video,
    now,
)
from lucid_core.money import sarvam_cost
from lucid_core.urls import SourceRef
from lucid_core.youtube import VideoInfo
from lucid_pacing.ffmpeg import RenderError

log = logging.getLogger("lucid.pipeline")

ENGINES = ("auto", "captions", "gemini", "sarvam")
# Errors another way of reading the video might get around.
FETCH_ERRORS = {"blocked", "fetch_failed", "region_blocked", "too_large"}


# Looking a link up ------------------------------------------------------------------------------


def describe(ref: SourceRef, user_id: str) -> VideoInfo:
    """Title, length and embed permission: the Data API with a key, else oEmbed and yt-dlp.

    The Data API names the channel but not its @handle, so oEmbed is asked for that.
    Without a key only yt-dlp can tell that a video is unlisted, so it is asked before Gemini sees
    the link. YouTube blocks it on most servers. Then the length comes from Gemini, which itself
    refuses links that aren't public."""
    known = None
    if ref.platform == "youtube":
        if key := find_key(user_id, "youtube"):
            info = youtube.video_details(ref.source_id, key)
            named = youtube.oembed(ref.url)
            info.handle = named.handle if named else ""
            return info
        known = youtube.oembed(ref.url)
    try:
        info = ytdlp.metadata(ref.url)
    except LucidError as error:
        key = find_key(user_id, "gemini")
        if not known or not key or error.code not in FETCH_ERRORS:
            raise
        try:
            known.duration_sec = transcribe.youtube_length(key, MODELS[0], ref.url)
        except LucidError as problem:
            log.info("Gemini could not measure %s (%s)", ref.source_id, problem.code)
        if not known.duration_sec:
            raise
        return known
    if ref.platform == "youtube":
        if info.get("availability") == "unlisted":
            raise youtube.unlisted()
        if info.get("live_status") in ("is_live", "is_upcoming"):
            raise LucidError(422, "not_ready", "This live stream hasn't finished yet.")
    # Without a length there is no honest price to show, so nothing may start.
    if not info.get("duration"):
        message = (
            "This live stream hasn't finished yet."
            if ref.platform == "youtube"
            else "Lucid couldn't tell how long this X video is, so it won't guess the price."
        )
        raise LucidError(422, "not_ready", message)
    return VideoInfo(
        title=known.title if known else (info.get("title") or "Untitled video"),
        channel=known.channel if known else (info.get("uploader") or ""),
        handle=(known.handle if known else "") or _handle(info),
        description=(info.get("description") or "")[:4000],
        duration_sec=round(info.get("duration") or 0),
        # oEmbed answers 401 for videos whose owner has turned embedding off.
        embeddable=ref.platform != "youtube" or known is not None,
    )


def _handle(info: dict[str, Any]) -> str:
    name = str(info.get("uploader_id") or "")
    return f"@{name.lstrip('@')}" if name else ""


def guess_language(user_id: str, title: str, channel: str, handle: str = "") -> str | None:
    return classify(
        title, channel, settings_resolver.for_channel(user_id, channel, handle).native_lang
    )


# Choosing an engine -----------------------------------------------------------------------------


def media_model(model: Model) -> Model:
    """The Gemini model that listens: the picked one if it is Gemini, else the cheapest."""
    return model if model.provider == "gemini" else MODELS[0]


def plan_engines(
    engine: str, platform: str, duration: float, indic: bool, providers: set[str], has_media: bool
) -> list[str]:
    """Engines to try, in order. YouTube follows the measured order: Gemini reads the link itself
    first (no download, so no bot check), then yt-dlp, and an upload when both fail. With the sound
    at hand Indic talks go to Sarvam, which alone writes Tamil, Hindi and Sanskrit mixed with
    English the way it was said."""
    remote = platform == "youtube" and not has_media
    can_sarvam = "sarvam" in providers and duration <= transcribe.SARVAM_BATCH_MAX_SEC
    gemini = "gemini-url" if remote else "gemini-audio"
    if engine == "sarvam":
        return ["sarvam"]
    if engine == "gemini":
        return [gemini]
    if engine == "captions":
        if platform != "youtube":
            raise LucidError(
                422, "no_captions", "Only YouTube videos have captions. Pick another source first."
            )
        return ["captions"]
    order = [gemini] if "gemini" in providers else []
    if remote:
        order.append("captions")
    if can_sarvam:
        after_gemini = 1 if remote and "gemini" in providers else 0
        order.insert(after_gemini if indic else len(order), "sarvam")
    if not order:
        raise LucidError(
            424, "missing_key", "Add a Gemini or Sarvam key in Settings first.", provider="gemini"
        )
    return order


def engine_cost(engine: str, model: Model, duration: float) -> int:
    if engine == "sarvam":
        return sarvam_cost(duration)
    if engine == "captions":
        return 0
    fps = transcribe.GEMINI_VIDEO_FPS if engine == "gemini-url" else 0
    return transcribe.gemini_cost(media_model(model), duration, fps)


def estimate_transcript(engines: list[str], model: Model, duration: float) -> int:
    """The dearest engine in the plan, so a fallback can never cost more than was agreed."""
    return max(engine_cost(e, model, duration) for e in engines)


def estimate_reading(model: Model, duration: float, choices: settings_resolver.Choices) -> int:
    """Overview plus the comments summary, with the wishes that are added to both prompts."""
    overview = settings_resolver.guidance(choices, "summary", "insights")
    comments = settings_resolver.guidance(choices, "comments")
    return analysis.estimate_from_duration(
        model, duration, wishes=overview
    ) + analysis.estimate_from_duration(model, 800, analysis.COMMENT_TOKENS, comments)


def plan_job(
    user_id: str,
    engine: str,
    platform: str,
    duration: float,
    indic: bool,
    model: Model,
    has_media: bool,
    choices: settings_resolver.Choices,
) -> tuple[dict[str, Any], int]:
    """(the job's params, estimate for reading the video and writing the overview)"""
    providers = available_providers(user_id)
    engines = plan_engines(engine, platform, duration, indic, providers, has_media)
    reading = estimate_reading(model, duration, choices)
    params = {"engines": engines, "model_id": model.id, "reading_micro_usd": reading}
    return params, estimate_transcript(engines, model, duration) + reading


# The worker's side ------------------------------------------------------------------------------


@dataclass
class JobContext:
    """A running job's link back to the database. Every write checks the lease is still ours."""

    job_id: str
    worker_id: str
    provider_job_id: str | None = None
    provider_state: dict[str, Any] = field(default_factory=dict)
    stopping: threading.Event = field(default_factory=threading.Event)

    def check_lease(self, session: Session) -> Job:
        """For the pipeline's own writes: call it first, inside the same transaction."""
        return jobs.own(session, self.job_id, self.worker_id)

    def progress(self, percent: int, label: str, eta_sec: int | None = None) -> None:
        jobs.set_progress(self.job_id, self.worker_id, percent, label, eta_sec)

    def check_stopping(self) -> None:
        if self.stopping.is_set():
            raise jobs.Interrupted

    def charge(self, micro: int) -> None:
        jobs.add_charge(self.job_id, self.worker_id, micro)

    def checkpoint(self, provider_job_id: str | None, state: dict[str, Any]) -> None:
        jobs.save_checkpoint(self.job_id, self.worker_id, provider_job_id, state)
        self.provider_job_id, self.provider_state = provider_job_id, state


class _JobMeter(Meter):
    """Records each charge on the job as it happens, so a crash can't lose it."""

    def __init__(self, context: JobContext) -> None:
        super().__init__()
        self.context = context

    def add(self, micro: int) -> None:
        super().add(micro)
        self.context.charge(micro)


def _artifact(video_id: str) -> MediaArtifact | None:
    with read_session() as session:
        return media.source_artifact(session, video_id)


def _fetch_media(video: Video, folder: Path, context: JobContext) -> None:
    """Save a playable copy when the page can't embed the original."""
    needs_copy = video.platform == "x" or (video.platform == "youtube" and not video.embeddable)
    if not needs_copy or _artifact(video.id):
        return
    context.progress(5, "Getting the video")
    try:
        renders.hold(context, *renders.source_space(video, True))
        path = ytdlp.download_video(
            video.source_url or "", folder / "video", lambda _: cache.check_floor()
        )
        renders.save(video, media.prepare_artifact(path), "fetched", context)
    except LucidError as error:
        if video.platform == "x":
            raise
        log.info("No playable copy of %s (%s); the page links to it", video.source_id, error.code)
        renders.hold(context, 0, 0)


def _hear(
    video: Video,
    source: Path,
    duration: float,
    context: JobContext,
    source_id: str | None = None,
) -> None:
    """Draw the sound and find its pauses, once for each file."""
    _save_waveform(video.id, media.waveform(source), context, source_id)
    _find_pauses(video, source, duration, context, source_id)


def _run_engine(
    engine: str, video: Video, model: Model, folder: Path, context: JobContext
) -> transcribe.Result:
    url = video.source_url or ""
    if engine == "captions":
        found = ytdlp.captions(url, folder / "captions")
        words, timed = parse_json3(found[1]) if found else ([], False)
        if not words:
            raise LucidError(422, "no_captions", "This video doesn't have captions.")
        language = found[0] if found else None
        return transcribe.Result("captions", language, paragraphs(words), words if timed else None)
    if engine == "gemini-url":
        key = require_key(video.user_id, "gemini")
        return transcribe.gemini_youtube(key, media_model(model), url, video.duration_sec, context)

    key = require_key(video.user_id, "sarvam" if engine == "sarvam" else "gemini")
    if engine == "sarvam" and context.provider_state.get("started"):
        return transcribe.sarvam_resume(key, context)
    artifact = _artifact(video.id)
    if artifact:
        source = media.artifact_path(artifact)
        duration = artifact.duration_ms / 1000
    else:
        context.progress(10, "Getting the sound")
        renders.hold(context, 0, renders.source_space(video, False)[1])
        source = ytdlp.download_audio(url, folder / "audio", lambda _: cache.check_floor())
        duration = media.probe(source)["duration_ms"] / 1000
        _hear(video, source, duration, context, source_id=None)
    if engine == "gemini-audio":
        return transcribe.gemini_audio(key, media_model(model), source, duration, folder, context)
    speech = media.speech_audio(source, folder / "speech.mp3")
    preset = settings_resolver.for_channel(video.user_id, video.channel, video.channel_handle)
    terms = keyterms(video.native_lang, preset.keyterms)
    return transcribe.sarvam(key, speech, duration, terms, context)


def _save_waveform(
    video_id: str,
    waveform: dict[str, Any],
    context: JobContext,
    source_id: str | None = None,
) -> None:
    with write_session() as session:
        context.check_lease(session)
        current = media.source_artifact(session, video_id)
        if (current.id if current else None) == source_id:
            session.execute(update(Video).where(Video.id == video_id).values(waveform=waveform))


def _find_pauses(
    video: Video,
    source: Path,
    duration: float,
    context: JobContext,
    source_id: str | None = None,
) -> None:
    """A bonus while the sound is at hand: pacing then works right away. It never costs the job."""

    def tick(share: float) -> None:
        context.progress(12 + round(8 * share), "Finding the pauses")

    try:
        renders.listen(video, source, duration, context, tick, source_id)
    except RenderError as error:
        log.warning("Pauses of %s not found: %s", video.id, error)


def _transcribe(
    video: Video, engines: list[str], model: Model, folder: Path, context: JobContext
) -> None:
    context.progress(12, "Listening to the talk")
    # What an earlier attempt paid for comes first: a started Sarvam job, or finished Gemini windows.
    paid = "sarvam" if context.provider_state.get("started") else "gemini"
    if context.provider_state:
        engines = sorted(engines, key=lambda engine: not engine.startswith(paid))
    result, blocked = None, None
    with read_session() as session:
        choices = settings_resolver.for_video(session, video)
    for engine in engines:
        cost = engine_cost(engine, model, video.duration_sec)
        needed = cost + estimate_reading(model, video.duration_sec, choices)
        if blocked and cost and needed > jobs.room(context.job_id):
            log.info("%s would cost more than was agreed for %s", engine, video.source_id)
            continue
        try:
            result = _run_engine(engine, video, model, folder, context)
            break
        except LucidError as error:
            if engine == engines[-1] and not blocked:
                raise
            log.info("%s could not read %s (%s)", engine, video.source_id, error.code)
            if error.code in ("no_speech", "over_cap"):
                raise
            if engine == "sarvam" and context.provider_state.get("started"):
                raise  # paid job is still active; a retry collects it instead of using captions
            # When everything fails, "YouTube blocked this server" matters most: an upload fixes it.
            blocked = error if error.code in FETCH_ERRORS or blocked is None else blocked
    if result is None:
        assert blocked
        raise blocked
    _store_transcript(video, result, context)


def _store_transcript(video: Video, result: transcribe.Result, context: JobContext) -> None:
    segments = [
        {"start": round(p["start"], 2), "end": round(p["end"], 2)} for p in result.paragraphs
    ]
    texts = [p["text"] for p in result.paragraphs]
    with write_session() as session:
        context.check_lease(session)
        row = session.get_one(Video, video.id)
        analysis.forget_derived(session, video.id)
        session.merge(
            Transcript(
                video_id=video.id,
                job_id=context.job_id,
                engine=result.engine,
                language_code=result.language,
                timestamps_approx=result.approx,
                segments=segments,
                scripts={"codemix": texts},
                words=result.words,
                created_at=now(),
            )
        )
        analysis.index_text(session, video.id, "codemix", texts)
        if not row.indic_override:
            row.native_lang = classify_transcript(result.language, " ".join(texts), row.native_lang)
            row.indic_mode = row.native_lang is not None
        row.duration_sec = row.duration_sec or round(segments[-1]["end"])


def _read(video: Video, model: Model, context: JobContext) -> None:
    """Write the overview, and let it settle whether the talk is Indic if we only had a guess."""
    context.progress(70, "Finding the key ideas")
    heard = analysis.make_overview(video.user_id, video, model, _JobMeter(context))
    with write_session() as session:
        context.check_lease(session)
        row = session.get_one(Video, video.id)
        transcript = session.get_one(Transcript, video.id)
        if not row.indic_override:
            # Words actually heard beat the model's opinion, which beats a guess from the title.
            text = " ".join(transcript.scripts["codemix"])
            spoken = classify_transcript(transcript.language_code, text, guess=None)
            row.native_lang = spoken or (None if heard == "none" else row.native_lang or heard)
            row.indic_mode = row.native_lang is not None


def _comments(video: Video, model: Model, context: JobContext) -> None:
    """Comments are a bonus: a YouTube quota problem must not fail the whole video."""
    if video.platform != "youtube":
        return
    context.progress(90, "Reading the comments")
    try:
        cache = youtube.load_comments(video.source_id, find_key(video.user_id, "youtube"))
        if cache and cache.comments:
            analysis.make_comments_tldr(video.user_id, video, model, cache, _JobMeter(context))
    except LucidError as error:
        log.info("Comments skipped for %s: %s", video.source_id, error.code)


def _read_talk(job: Job, video: Video, folder: Path, context: JobContext) -> None:
    with read_session() as session:
        transcript = session.get(Transcript, job.video_id)
    model = find_model(job.params["model_id"])
    if job.kind == "ingest":
        _fetch_media(video, folder, context)
    # Whichever way the words are read: captions and Gemini's link never open the file.
    artifact = _artifact(video.id)
    if artifact and not (video.silence_map and video.silence_map["source"] == "vad"):
        _hear(
            video,
            media.artifact_path(artifact),
            artifact.duration_ms / 1000,
            context,
            source_id=artifact.id,
        )
    if transcript is None or transcript.job_id != job.id:
        _transcribe(video, job.params["engines"], model, folder, context)
    with read_session() as session:
        video = session.get_one(Video, job.video_id)
    if not analysis.latest(video.id, "summary", "", model.id):
        _read(video, model, context)
    if job.kind == "ingest":
        _comments(video, model, context)


def run_job(job: Job, worker_id: str, stopping: threading.Event | None = None) -> None:
    """Do one claimed job. Steps finished by an earlier attempt are not repeated. Media jobs also
    stop when `stopping` is set, and go back in the queue."""
    context = JobContext(
        job.id,
        worker_id,
        job.provider_job_id,
        job.provider_state or {},
        stopping or threading.Event(),
    )
    # Beside the finished files: the space was checked there, and /tmp may be memory.
    folder = cache.scratch_folder(job.id)
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    try:
        with read_session() as session:
            video = session.get_one(Video, job.video_id)
        (renders.run if job.kind in jobs.MEDIA else _read_talk)(job, video, folder, context)
        jobs.finish(job.id, worker_id, "done")
    except jobs.Interrupted:
        jobs.hand_back(job.id, worker_id)
    except jobs.LostLease:
        log.warning("Job %s was taken over by another worker", job.id)
    except jobs.Cancelled:
        jobs.finish(job.id, worker_id, *jobs.CANCELLED)
    except LucidError as error:
        jobs.finish(job.id, worker_id, "failed", error.code, error.message)
    except Exception:
        log.exception("Job %s failed", job.id)
        jobs.finish(
            job.id, worker_id, "failed", "internal", "Something went wrong on our side. Try again."
        )
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# Housekeeping -----------------------------------------------------------------------------------


def upload_folder(upload_id: str) -> Path:
    return get_settings().media_dir / "staging" / upload_id


def reopen_uploads() -> None:
    """At startup nobody can be finishing an upload, so one marked that way was cut off by a crash.
    Its parts are still there and finishing starts over from them."""
    with write_session() as session:
        session.execute(
            update(UploadSession).where(UploadSession.status == "completing").values(status="open")
        )


def prune() -> None:
    """Delete YouTube API data older than 30 days, and uploads nobody finished."""
    with write_session() as session:
        stale = session.scalars(
            select(CommentsCache.source_id).where(CommentsCache.expires_at <= now())
        ).all()
        if stale:
            videos = select(Video.id).where(Video.platform == "youtube", Video.source_id.in_(stale))
            session.execute(
                delete(Analysis).where(Analysis.kind == "comments", Analysis.video_id.in_(videos))
            )
            session.execute(delete(CommentsCache).where(CommentsCache.source_id.in_(stale)))
        expired = session.scalars(
            select(UploadSession).where(UploadSession.expires_at <= now())
        ).all()
        folders = [upload_folder(row.id) for row in expired]
        for row in expired:
            session.delete(row)
    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)
    cache.evict_if_needed()
    _expire_metadata()


def _expire_metadata() -> None:
    """Fetch Data API details afresh when they turn 30 days old, or drop every one of them.

    What replaces them carries no storage limit: oEmbed's title, and the length we measured."""
    with read_session() as session:
        rows = session.scalars(select(Video).where(Video.metadata_expires_at <= now())).all()
    for video in rows:
        fresh, expires = None, None
        has_key = False
        try:
            if key := find_key(video.user_id, "youtube"):
                has_key = True
                fresh = youtube.video_details(video.source_id, key)
                expires = now() + youtube.ttl()
        except LucidError as error:
            log.info("Details of %s could not be refreshed (%s)", video.source_id, error.code)
            if has_key and error.code not in (
                "deleted",
                "private",
                "unlisted",
                "not_found",
                "restricted",
            ):
                # Drop expired API data now, and retry once the outage or quota lifts.
                expires = now() + 3600
        if fresh is None:
            # oEmbed only describes videos that can be embedded.
            fresh = youtube.oembed(video.source_url or "")
            fresh = fresh or VideoInfo(title="YouTube video", embeddable=False)
            fresh.duration_sec = _measured_length(video.id)
        with write_session() as session:
            session.execute(
                update(Video)
                .where(Video.id == video.id)
                .values(
                    title=fresh.title,
                    channel=fresh.channel,
                    # The Data API doesn't give the handle, and it came from elsewhere, so it stays.
                    channel_handle=fresh.handle or video.channel_handle,
                    description=fresh.description,
                    duration_sec=fresh.duration_sec,
                    embeddable=fresh.embeddable,
                    metadata_expires_at=expires,
                )
            )


def _measured_length(video_id: str) -> int:
    if artifact := _artifact(video_id):
        return round(artifact.duration_ms / 1000)
    with read_session() as session:
        transcript = session.get(Transcript, video_id)
    return round(transcript.segments[-1]["end"]) if transcript else 0
