"""The free media jobs: finding a talk's pauses, the faster MP4, and the car audio."""

from __future__ import annotations

import logging
import shutil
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
LENGTH_SLACK = 5  # seconds a site's idea of the length may be off from the file's
MADE_KIND = {"pace_mp4": "paced_mp4", "car_m4a": "car_m4a"}
WAITING_TO_SHOW_ETA = 3  # seconds of work before the first guess
LABELS = {
    "pace_map": "Finding the pauses",
    "pace_mp4": "Rendering the faster video",
    "car_m4a": "Rendering the car audio",
}
BLOCKED = {"blocked", "fetch_failed", "region_blocked", "too_large", "age_restricted"}


class Context(Protocol):
    """The part of a running job these steps need."""

    def check_lease(self, session: Session) -> Job: ...
    def progress(self, percent: int, label: str, eta_sec: int | None = None) -> None: ...
    def check_stopping(self) -> None: ...


def silence_map(session: Session, video: Video) -> dict[str, Any] | None:
    """What was heard in the sound, else long gaps between exactly timed words, else nothing."""
    if video.silence_map:
        return video.silence_map
    transcript = session.get(Transcript, video.id)
    return vad.from_words(transcript.words, transcript.timestamps_approx) if transcript else None


# Asking for one ---------------------------------------------------------------------------------


def _whole(video: Video, kind: str) -> bool:
    """Audio of an X post is rarely offered on its own, and the page can play the video anyway."""
    return kind == "pace_mp4" or video.platform == "x"


def source_space(video: Video, whole: bool) -> tuple[int, int]:
    """(bytes that stay, bytes needed on the way) for fetching the talk. Without a known length it
    could be as large as a fetched file may be."""
    size = get_settings().render_source_max_mb * MB
    if video.duration_sec:
        size = min(video.duration_sec * (SOURCE_VIDEO if whole else SOURCE_AUDIO), size)
    # Picture and sound arrive as two files and are then joined into a third.
    return size, size * 2 if whole else size


def _render_space(
    kind: str, seconds: float, heard: dict[str, Any] | None, pacing: PacingConfig
) -> tuple[int, int]:
    """(bytes of the finished file, bytes needed beside it)"""
    if kind == "pace_map" or not seconds:
        return 0, 0
    if not (heard and heard["source"] == "vad"):
        # Until someone has listened, all of it may be music, which keeps its own speed.
        speed = 1.0 if pacing.keep_music else pacing.speech_speed
        heard, pacing = None, pacing.model_copy(update={"speech_speed": speed})
    segments = plan(seconds, heard, pacing)
    out = segments[-1].out_end if segments else 0
    if kind == "pace_mp4":
        return int(MADE_VIDEO * out), int(MADE_VIDEO * out)
    return int(MADE_AUDIO * out), int(RAW_SOUND * out)


def check_range(start_sec: float | None, end_sec: float | None, seconds: float) -> None:
    """Refuse a part that isn't in the talk. `seconds` is 0 when its length isn't known yet."""
    start = start_sec or 0
    if end_sec is not None and end_sec <= start:
        raise LucidError(422, "bad_range", "The end has to come after the start.")
    if seconds and (start >= seconds or (end_sec or 0) > seconds + LENGTH_SLACK):
        raise LucidError(
            422, "bad_range", "That part is outside the talk. Pick the part again in Tune pacing."
        )


def hold(context: Context, keep_bytes: int, work_bytes: int) -> None:
    """Reserve space for the running job, in place of what it held."""
    with write_session() as session:
        files = cache.reserve(session, context.check_lease(session), keep_bytes, work_bytes)
    cache.delete_files(files)


def start(
    video_id: str, kind: str, change: PacingChange | None = None, again: Job | None = None
) -> Job:
    """Queue a render with the video's settings, after making sure there is room for it. `again` is
    a stopped job to repeat with its own settings: it may have been for one part of the talk, and
    the whole of it must not reach the podcast feed instead."""
    with write_session() as session:
        video = session.get_one(Video, video_id)
        source = media.source_artifact(session, video_id, need_video=kind == "pace_mp4")
        if source is None and not video.source_url:
            if media.source_artifact(session, video_id):
                raise LucidError(
                    422, "sound_only", "This talk has no picture. Render Car Audio instead."
                )
            raise LucidError(422, "needs_upload", "Upload the video file first.")
        if again:
            pacing = PacingConfig(**again.params["pacing"])
        else:
            pacing = settings_resolver.for_video(session, video).pacing.model_copy(
                update=change.model_dump(exclude_unset=True, exclude_none=True) if change else {}
            )
        seconds = source.duration_ms / 1000 if source else video.duration_sec
        if kind != "pace_map":
            check_range(pacing.chapter_start_sec, pacing.chapter_end_sec, seconds)
        made, scratch = _render_space(kind, seconds, video.silence_map, pacing)
        fetched, fetching = (0, 0) if source else source_space(video, _whole(video, kind))
        # A file made before is replaced, and until then it counts as used.
        old = media.rendered_artifact(session, video_id, MADE_KIND[kind]) if made else None
        keep = fetched + made - (old.size_bytes if old else 0)
        job = jobs.enqueue_media(session, video, kind, {"pacing": pacing.model_dump()})
        files = cache.reserve(session, job, keep, max(fetching, fetched + made + scratch))
    cache.delete_files(files)
    return job


def source_attached(video_id: str, has_picture: bool) -> Job | None:
    """Someone gave Lucid the file of a talk it couldn't fetch. Carry on with what was waiting for
    it, or else find its pauses. All of it is free, and none of it may lose the file."""
    with read_session() as session:
        newest = [jobs.newest(session, video_id, (kind,)) for kind in jobs.MEDIA]
    waiting = {
        job.kind: job
        for job in newest
        if job and job.error_code == "needs_upload" and (has_picture or job.kind != "pace_mp4")
    }
    first = None
    for kind, old in (waiting or {"pace_map": None}).items():
        try:
            job = start(video_id, kind, again=old)
            first = first or job
        except LucidError as error:
            log.info("%s of %s not started: %s", kind, video_id, error.code)
            if old:  # it no longer waits for a file: say what stops it now
                with write_session() as session:
                    row = session.get_one(Job, old.id)
                    row.error_code, row.error_message = error.code, error.message
                    jobs.add_event(session, row)
    return first


# Doing it ---------------------------------------------------------------------------------------


class Progress:
    """Turns steps from 0 to 1 into the job's progress, at most once a second. It is also where a
    render finds out that someone pressed Stop, the worker is shutting down or the disk is full."""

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
            cache.check_floor()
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


def listen(
    video: Video,
    source: Path,
    seconds: float,
    context: Context,
    tick: Any,
    source_id: str | None = None,
) -> dict[str, Any]:
    """Save where the pauses and the music are, unless the video's source file changed."""
    found = vad.listen(source, seconds, tick)
    with write_session() as session:
        context.check_lease(session)
        current = media.source_artifact(session, video.id)
        if (current.id if current else None) == source_id:
            session.execute(update(Video).where(Video.id == video.id).values(silence_map=found))
    return found


def _source(
    video: Video, kind: str, pacing: PacingConfig, folder: Path, context: Context, show: Progress
) -> MediaArtifact:
    """The talk's file, fetched and kept when it isn't here yet."""
    need_video = kind == "pace_mp4"
    with read_session() as session:
        saved = media.source_artifact(session, video.id, need_video)
    if saved:
        return saved
    if not video.source_url:
        raise LucidError(422, "needs_upload", "Upload the video file first.")
    show.context.progress(1, "Getting the video" if need_video else "Getting the sound")
    whole = _whole(video, kind)
    fetch = ytdlp.download_video if whole else ytdlp.download_audio
    tick = show.step("Getting the video" if whole else "Getting the sound", 1, 20)
    try:
        path = fetch(video.source_url, folder / "source", tick)
    except LucidError as error:
        if error.code in BLOCKED:
            raise LucidError(422, "needs_upload", error.message) from error
        raise
    staged = media.prepare_artifact(path)
    try:
        seconds = staged.duration_ms / 1000
        if kind != "pace_map":
            check_range(pacing.chapter_start_sec, pacing.chapter_end_sec, seconds)
        # Now the length is certain, and so is the space the render itself needs.
        after = _render_space(kind, seconds, video.silence_map, pacing)
    except BaseException:
        staged.target.unlink(missing_ok=True)
        raise
    return save(video, staged, "fetched", context, after)


def save(
    video: Video,
    staged: media.StagedArtifact,
    origin: str,
    context: Context,
    after: tuple[int, int] = (0, 0),
    **more: Any,
) -> MediaArtifact:
    """Record a finished file, if its real size fits. A render replaces the one made with earlier
    settings. `after` is what the job has yet to make: (finished file, scratch beside it)."""
    try:
        with write_session() as session:
            job = context.check_lease(session)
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
            made, scratch = after
            replaced = sum(row.size_bytes for row in old)
            grown = staged.size_bytes - replaced
            files = cache.reserve(session, job, grown + made, made + scratch - replaced)
            job.reserved_keep_bytes = made  # this file is about to count as used
            for row in old:
                session.delete(row)
            row = media.record_artifact(session, video.user_id, video.id, staged, origin, **more)
    except BaseException:
        staged.target.unlink(missing_ok=True)
        raise
    cache.delete_files([*files, *(row.file_path for row in old)])
    return row


def run(job: Job, video: Video, folder: Path, context: Context) -> None:
    show = Progress(context)
    pacing = PacingConfig(**job.params["pacing"])
    source = _source(video, job.kind, pacing, folder, context, show)
    path, seconds = media.artifact_path(source), source.duration_ms / 1000
    label = LABELS[job.kind]
    found: dict[str, Any] | None = None
    try:
        if job.kind == "pace_map" or not video.silence_map or video.silence_map["source"] != "vad":
            only = job.kind == "pace_map"
            tick = show.step(LABELS["pace_map"], 20, 99 if only else 35, timed=only)
            found = listen(video, path, seconds, context, tick, source.id)
        if job.kind == "pace_map":
            if not video.waveform:
                bars = media.waveform(path)
                with write_session() as session:
                    context.check_lease(session)
                    current = media.source_artifact(session, video.id)
                    if current is not None and current.id == source.id:
                        session.execute(
                            update(Video).where(Video.id == video.id).values(waveform=bars)
                        )
            return
        with read_session() as session:
            heard = session.get_one(Video, video.id).silence_map or found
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
    shutil.rmtree(folder, ignore_errors=True)  # so the last look at the disk is what it will stay
    save(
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
