"""ffmpeg and ffprobe helpers, and saving playable media files."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from array import array
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import func, literal_column, select, update
from sqlalchemy.orm import Session

from lucid_core.config import get_settings
from lucid_core.db import write_session
from lucid_core.errors import LucidError
from lucid_core.models import ACTIVE, Job, MediaArtifact, UploadSession, Video, new_id, now

BARS = 140
_RATE = 8000
_FRAME = 400  # 50 ms
PAUSE_SEC = 0.6
# Two files can be saved within one second of the clock.
NEWEST = (MediaArtifact.created_at.desc(), literal_column("media_artifacts.rowid").desc())
# What browsers can play, by ffprobe container and then codec.
_CONTAINERS = {
    "mov": ("mp4", "mp4"),
    "matroska": ("webm", "webm"),
    "mp3": ("mp3", "mpeg"),
    "wav": ("wav", "wav"),
    "ogg": ("ogg", "ogg"),
}
_VIDEO_CODECS = {"h264", "vp8", "vp9", "av1", "hevc"}
_AUDIO_CODECS = {"aac", "mp3", "opus", "vorbis", "flac", "pcm_s16le"}


def check_disk(needed_bytes: int) -> None:
    """Keep a floor of free space so uploads can't fill the disk other services share."""
    settings = get_settings()
    settings.media_dir.mkdir(parents=True, exist_ok=True)
    if (
        shutil.disk_usage(settings.media_dir).free - needed_bytes
        < settings.disk_free_floor_gb * 1024**3
    ):
        raise LucidError(507, "disk_full", "The server is low on space. Try a smaller file.")


def probe(path: Path) -> dict[str, Any]:
    """Check that a file is real, playable media. Returns {kind, mime_type, suffix, duration_ms}."""
    invalid = LucidError(422, "bad_media", "That file isn't a video or audio file Lucid can play.")
    done = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-show_format",
            "-show_streams",
            "-of",
            "json",
            "-i",
            f"file:{path}",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if done.returncode:
        raise invalid
    info = json.loads(done.stdout)
    container = info.get("format", {}).get("format_name", "").split(",")[0]
    duration = float(info.get("format", {}).get("duration") or 0)
    if container not in _CONTAINERS or duration <= 0:
        raise invalid
    streams = info.get("streams", [])
    is_cover = lambda s: s.get("disposition", {}).get("attached_pic")  # noqa: E731
    video = [s for s in streams if s["codec_type"] == "video" and not is_cover(s)]
    audio = [s for s in streams if s["codec_type"] == "audio"]
    if not audio:
        raise LucidError(
            422, "no_audio", "That file has no sound, so there is nothing to transcribe."
        )
    if (
        any(s["codec_name"] not in _VIDEO_CODECS for s in video)
        or audio[0]["codec_name"] not in _AUDIO_CODECS
    ):
        raise invalid
    if duration > get_settings().upload_max_hours * 3600:
        raise LucidError(
            422, "too_long", f"Files can be up to {get_settings().upload_max_hours:g} hours long."
        )
    suffix, subtype = _CONTAINERS[container]
    kind = "video" if video else "audio"
    return {
        "kind": kind,
        "mime_type": f"{kind}/{subtype}",
        "suffix": suffix,
        "duration_ms": round(duration * 1000),
    }


def file_sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


@dataclass(frozen=True)
class StagedArtifact:
    id: str
    kind: str
    mime_type: str
    file_path: str
    sha256: str
    size_bytes: int
    duration_ms: int
    target: Path


def prepare_artifact(
    source: Path, sha256: str | None = None, facts: dict[str, Any] | None = None
) -> StagedArtifact:
    """Validate, hash and move a file into the media folder without holding a DB write lock."""
    info = facts if facts is not None else probe(source)
    artifact_id = new_id()
    relative = f"artifacts/{artifact_id}.{info['suffix']}"
    target = get_settings().media_dir / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    checksum, size = sha256 or file_sha256(source), source.stat().st_size
    shutil.move(source, target)
    return StagedArtifact(
        id=artifact_id,
        kind=info["kind"],
        mime_type=info["mime_type"],
        file_path=relative,
        sha256=checksum,
        size_bytes=size,
        duration_ms=info["duration_ms"],
        target=target,
    )


def record_artifact(
    session: Session, user_id: str, video_id: str, staged: StagedArtifact, origin: str, **more: Any
) -> MediaArtifact:
    """Insert a previously prepared artifact inside an active write transaction."""
    if origin != "rendered":
        # The talk's own file knows how long it is, when no site could say.
        session.execute(
            update(Video)
            .where(Video.id == video_id, Video.duration_sec == 0)
            .values(duration_sec=round(staged.duration_ms / 1000))
        )
    row = MediaArtifact(
        id=staged.id,
        user_id=user_id,
        video_id=video_id,
        kind=staged.kind,
        mime_type=staged.mime_type,
        file_path=staged.file_path,
        sha256=staged.sha256,
        size_bytes=staged.size_bytes,
        duration_ms=staged.duration_ms,
        origin=origin,
        **more,
    )
    session.add(row)
    return row


def store_artifact(
    session: Session, user_id: str, video_id: str, source: Path, origin: str = "upload"
) -> MediaArtifact:
    """Validate a file, move it into the media folder and record it."""
    return record_artifact(session, user_id, video_id, prepare_artifact(source), origin)


def source_artifact(
    session: Session, video_id: str, need_video: bool = False
) -> MediaArtifact | None:
    """The newest file of the talk itself, never one rendered from it."""
    kinds = ("video",) if need_video else ("video", "audio")
    return session.scalar(
        select(MediaArtifact)
        .where(MediaArtifact.video_id == video_id, MediaArtifact.kind.in_(kinds))
        .order_by(*NEWEST)
        .limit(1)
    )


def rendered_artifact(session: Session, video_id: str, kind: str) -> MediaArtifact | None:
    return session.scalar(
        select(MediaArtifact)
        .where(MediaArtifact.video_id == video_id, MediaArtifact.kind == kind)
        .order_by(*NEWEST)
        .limit(1)
    )


def touch(row: MediaArtifact) -> None:
    """Remember that a file was played, at most once a minute: a player asks for many ranges."""
    if now() - row.last_accessed_at >= 60:
        with write_session() as session:
            session.execute(
                update(MediaArtifact)
                .where(MediaArtifact.id == row.id)
                .values(last_accessed_at=now())
            )


def space_promised(session: Session) -> int:
    """Bytes still to be written by unfinished uploads (missing parts, then the joined file) and by
    renders that were accepted."""
    uploads = session.scalars(
        select(UploadSession).where(
            UploadSession.status != "complete", UploadSession.expires_at > now()
        )
    )
    arrived = lambda row: sum(  # noqa: E731
        min(row.chunk_size_bytes, row.expected_size - n * row.chunk_size_bytes)
        for n in row.received_chunks
    )
    renders = select(func.coalesce(func.sum(Job.reserved_disk_bytes), 0)).where(
        Job.status.in_(ACTIVE)
    )
    return sum(row.expected_size * 2 - arrived(row) for row in uploads) + int(
        session.scalar(renders) or 0
    )


def artifact_path(row: MediaArtifact) -> Path:
    """Absolute path of an artifact, refusing anything outside the media folder."""
    root = get_settings().media_dir.resolve()
    path = (root / row.file_path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise LucidError(404, "not_found", "That media file is no longer here.")
    return path


def _ffmpeg(args: list[str], timeout: int = 1800) -> None:
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-y", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if done.returncode:
        raise LucidError(422, "bad_media", "The sound in that file couldn't be read.")


def speech_audio(source: Path, target: Path, start: float = 0, length: float | None = None) -> Path:
    """16 kHz mono MP3, small enough to send for transcription."""
    clip = ["-ss", str(start)] if start else []
    clip += ["-t", str(length)] if length else []
    _ffmpeg(
        [
            *clip,
            "-i",
            f"file:{source}",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-b:a",
            "32k",
            str(target),
        ]
    )
    return target


def bars_from_peaks(peaks: list[int]) -> dict[str, Any]:
    """Peak levels (one per 50 ms) to BARS bars: height 0-9, and whether it is mostly a pause.

    In an hour-long talk one bar covers 25 seconds, and nearly every one holds some short pause."""
    if not peaks:
        return {"source": "audio", "bars": []}
    ordered = sorted(peaks)
    loud = ordered[int(len(ordered) * 0.95)] or 1
    quiet = max(ordered[int(len(ordered) * 0.05)] * 2, loud * 0.06)
    pause_frames, needed, run = set(), int(PAUSE_SEC * _RATE / _FRAME), 0
    for i, peak in enumerate([*peaks, loud + 1]):
        if peak <= quiet:
            run += 1
            continue
        if run >= needed:
            pause_frames.update(range(i - run, i))
        run = 0
    bars = []
    for n in range(BARS):
        low = n * len(peaks) // BARS
        high = max(low + 1, (n + 1) * len(peaks) // BARS)
        piece = peaks[low:high]
        level = sum(piece) / len(piece) if piece else 0
        bars.append(
            {
                "level": min(9, round(9 * level / (loud * 0.6))),
                "pause": sum(i in pause_frames for i in range(low, high)) * 2 > high - low,
            }
        )
    return {"source": "audio", "bars": bars}


def waveform(source: Path) -> dict[str, Any]:
    process = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            f"file:{source}",
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(_RATE),
            "-f",
            "s16le",
            "-",
        ],
        stdout=subprocess.PIPE,
    )
    assert process.stdout
    peaks = []
    while chunk := process.stdout.read(_FRAME * 2):
        samples = array("h", chunk[: len(chunk) // 2 * 2])
        peaks.append(max(max(samples), -min(samples)) if samples else 0)
    process.wait()
    return bars_from_peaks(peaks)
