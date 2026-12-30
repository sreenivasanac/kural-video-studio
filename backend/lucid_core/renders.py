"""The free media jobs: finding a talk's pauses, the faster MP4, and the car audio."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from lucid_core import analysis, cache, jobs, media, rss, settings_resolver, ytdlp
from lucid_core.config import get_settings
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError
from lucid_core.models import Job, MediaArtifact, Transcript, Video
from lucid_pacing import vad
from lucid_pacing.config import PacingChange, PacingConfig
from lucid_pacing.ffmpeg import RenderError
from lucid_pacing.planner import Segment, plan, time_map
from lucid_pacing.render_m4a import render_m4a
from lucid_pacing.render_mp4 import render_mp4

log = logging.getLogger("lucid.renders")

MB = 1024**2
# Bytes per second of talk, on the generous side: refusing early beats stopping half-way.
SOURCE_VIDEO, SOURCE_AUDIO = 200_000, 20_000
MADE_VIDEO, MADE_AUDIO, RAW_SOUND = 140_000, 8_500, 96_000
WAITING_TO_SHOW_ETA = 3  # seconds of work before the first guess
LABELS = {
    "pace_map": "Finding the pauses",
    "pace_mp4": "Rendering the faster video",
    "car_m4a": "Rendering the car audio",
}
BLOCKED = {"blocked", "fetch_failed", "region_blocked", "too_large", "age_restricted"}


class Context(Protocol):
    """The part of a running job these steps need."""

    def check_lease(self, session: Session) -> None: ...
    def progress(self, percent: int, label: str, eta_sec: int | None = None) -> None: ...
    def check_stopping(self) -> None: ...


def silence_map(session: Session, video: Video) -> dict[str, Any] | None:
    """What was heard in the sound, else long gaps between exactly timed words, else nothing."""
    if video.silence_map:
        return video.silence_map
    transcript = session.get(Transcript, video.id)
    return vad.from_words(transcript.words, transcript.timestamps_approx) if transcript else None


# Asking for one ---------------------------------------------------------------------------------


def _space(kind: str, seconds: float, speed: float, has_source: bool) -> tuple[int, int]:
    """(bytes kept afterwards, bytes needed while working)"""
    out = seconds / speed
    made = {"pace_map": 0, "pace_mp4": MADE_VIDEO, "car_m4a": MADE_AUDIO}[kind] * out
    scratch = {"pace_map": 0, "pace_mp4": made, "car_m4a": RAW_SOUND * out}[kind]
    source = 0.0
    if not has_source:
        rate = SOURCE_VIDEO if kind == "pace_mp4" else SOURCE_AUDIO
        source = min(seconds * rate, get_settings().render_source_max_mb * MB)
    return int(made + source), int(made + source + scratch)


def start(video_id: str, kind: str, change: PacingChange | None = None) -> Job:
    """Queue a render with the video's settings, after making sure there is room for it."""
    with write_session() as session:
        video = session.get_one(Video, video_id)
        source = media.source_artifact(session, video_id, need_video=kind == "pace_mp4")
        if source is None and not video.source_url:
            if media.source_artifact(session, video_id):
                raise LucidError(
                    422, "sound_only", "This talk has no picture. Render Car Audio instead."
                )
            raise LucidError(422, "needs_upload", "Upload the video file first.")
        choices = settings_resolver.for_video(session, video)
        pacing = choices.pacing.model_copy(
            update=change.model_dump(exclude_unset=True, exclude_none=True) if change else {}
        )
        seconds = source.duration_ms / 1000 if source else video.duration_sec
        keep, work = _space(kind, seconds, pacing.speech_speed, source is not None)
        job = jobs.enqueue_media(session, video, kind, {"pacing": pacing.model_dump()}, work)
        # After queueing, so this video's own files are in use and stay. Its reservation counts
        # as promised space by now.
        files = cache.make_room(session, keep, 0)
    cache.delete_files(files)
    return job


# Doing it ---------------------------------------------------------------------------------------


class Progress:
    """Turns steps from 0 to 1 into the job's progress, at most once a second. It is also where a
    render finds out that someone pressed Stop or the worker is shutting down."""

    def __init__(self, context: Context) -> None:
        self.context = context
        self.wrote = self.sent = 0.0
        self.shown = (-1, "")
        self.eta: int | None = None

    def step(self, label: str, low: int, high: int, timed: bool = False) -> Callable[[float], None]:
        """A step filling `low` to `high` percent. Only the last one can say how long is left."""
        began = time.monotonic()
        self.wrote = 0.0

        def tick(share: float) -> None:
            self.context.check_stopping()
            clock = time.monotonic()
            if clock - self.wrote < 1:
                return
            self.wrote = clock
            percent = round(low + (high - low) * min(1, max(0, share)))
            spent = clock - began
            if (percent, label) != self.shown or clock - self.sent >= 5:
                self.sent, self.shown = clock, (percent, label)
                known = timed and share > 0.01 and spent > WAITING_TO_SHOW_ETA
                self.eta = round(spent * (1 - share) / share) if known else None
            self.context.progress(*self.shown, self.eta)

        return tick


def listen(video: Video, source: Path, seconds: float, context: Context, tick: Any) -> None:
    """Save where the pauses and the music are."""
    found = vad.listen(source, seconds, tick)
    with write_session() as session:
        context.check_lease(session)
        session.execute(update(Video).where(Video.id == video.id).values(silence_map=found))


def _source(video: Video, kind: str, folder: Path, context: Context, show: Progress) -> Any:
    """The talk's file, fetched and kept when it isn't here yet."""
    need_video = kind == "pace_mp4"
    with read_session() as session:
        saved = media.source_artifact(session, video.id, need_video)
    if saved:
        return saved
    if not video.source_url:
        raise LucidError(422, "needs_upload", "Upload the video file first.")
    show.context.progress(1, "Getting the video" if need_video else "Getting the sound")
    # Audio of an X post is rarely offered on its own, and the page can play the video anyway.
    whole = need_video or video.platform == "x"
    fetch = ytdlp.download_video if whole else ytdlp.download_audio
    tick = show.step("Getting the video" if whole else "Getting the sound", 1, 20)
    try:
        path = fetch(video.source_url, folder / "source", tick)
    except LucidError as error:
        if error.code in BLOCKED:
            raise LucidError(422, "needs_upload", error.message) from error
        raise
    return _save(video, media.prepare_artifact(path), "fetched", context)


def _save(
    video: Video, staged: media.StagedArtifact, origin: str, context: Context, **more: Any
) -> MediaArtifact:
    """Record a finished file. A render replaces the one made with earlier settings."""
    try:
        with write_session() as session:
            context.check_lease(session)
            old = []
            if origin == "rendered":
                old = session.scalars(
                    select(MediaArtifact).where(
                        MediaArtifact.video_id == video.id, MediaArtifact.kind == staged.kind
                    )
                ).all()
            if staged.kind == "car_m4a":
                # New episodes go to the podcast feed. One taken out of it stays out.
                more["pinned"] = all(row.pinned for row in old)
            for row in old:
                session.delete(row)
            row = media.record_artifact(session, video.user_id, video.id, staged, origin, **more)
    except BaseException:
        staged.target.unlink(missing_ok=True)
        raise
    cache.delete_files([row.file_path for row in old])
    return row


def run(job: Job, video: Video, folder: Path, context: Context) -> None:
    show = Progress(context)
    source = _source(video, job.kind, folder, context, show)
    path, seconds = media.artifact_path(source), source.duration_ms / 1000
    label = LABELS[job.kind]
    try:
        if job.kind == "pace_map" or not video.silence_map or video.silence_map["source"] != "vad":
            only = job.kind == "pace_map"
            tick = show.step(LABELS["pace_map"], 20, 99 if only else 35, timed=only)
            listen(video, path, seconds, context, tick)
        if job.kind == "pace_map":
            if not video.waveform:
                bars = media.waveform(path)
                with write_session() as session:
                    context.check_lease(session)
                    session.execute(update(Video).where(Video.id == video.id).values(waveform=bars))
            return
        with read_session() as session:
            heard = session.get_one(Video, video.id).silence_map
        pacing = PacingConfig(**job.params["pacing"])
        segments = plan(seconds, heard, pacing)
        tick = show.step(label, 35, 99, timed=True)
        if job.kind == "pace_mp4":
            made = _mp4(path, segments, folder, tick)
        else:
            made = _m4a(video, path, segments, folder, tick)
    except RenderError as error:
        log.warning("%s of %s failed: %s", job.kind, video.id, error)
        raise LucidError(500, "render_failed", _explain(error)) from error
    staged, more = made
    _save(
        video, staged, "rendered", context,
        time_map_json=time_map(seconds, segments), pacing_json=pacing.model_dump(), **more,
    )  # fmt: skip
    if job.kind == "car_m4a":
        rss.ensure_feed(video.user_id)
    cache.evict_if_needed()


def _explain(error: RenderError) -> str:
    if "no sound" in str(error):
        return "This talk has no sound to render."
    return "The render stopped partway. Your transcript is safe."


def _facts(kind: str, mime_type: str, suffix: str, segments: list[Segment]) -> dict[str, Any]:
    length = round(segments[-1].out_end * 1000)
    return {"kind": kind, "mime_type": mime_type, "suffix": suffix, "duration_ms": length}


def _mp4(path: Path, segments: list[Segment], folder: Path, tick: Any) -> tuple[Any, dict]:
    out = folder / "faster.mp4"
    render_mp4(path, segments, folder, out, tick)
    facts = _facts("paced_mp4", "video/mp4", "mp4", segments)
    return media.prepare_artifact(out, facts=facts), {}


def _m4a(
    video: Video, path: Path, segments: list[Segment], folder: Path, tick: Any
) -> tuple[Any, dict]:
    out = folder / "car.m4a"
    made = render_m4a(path, segments, folder, out, tick, video.title, chapters(video.id))
    log.info("Car audio of %s: %s", video.id, made.report)
    facts = _facts("car_m4a", "audio/mp4", "m4a", segments)
    loud = {"lufs": made.loudness.lufs, "true_peak_dbtp": made.loudness.true_peak}
    return media.prepare_artifact(out, facts=facts), loud


def chapters(video_id: str) -> list[tuple[str, float]]:
    """(title, start in the talk in ms). The first starts with the talk, as players expect."""
    summary = analysis.latest(video_id, "summary", "")
    rows = summary.payload["chapters"] if summary else []
    return [(c["title"], 0.0 if i == 0 else c["start"] * 1000) for i, c in enumerate(rows)]
