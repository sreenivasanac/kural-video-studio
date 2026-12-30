"""Rows and files for the pacing, storage and feed tests."""

from pathlib import Path

from lucid_core import media
from lucid_core.db import write_session
from lucid_core.models import MediaArtifact, Transcript, User, Video

MAP = {
    "source_duration_ms": 100_000,
    "output_duration_ms": 80_000,
    "segments": [
        {"src_start_ms": 0, "src_end_ms": 100_000, "out_start_ms": 0, "out_end_ms": 80_000, "rate": 1.25}
    ],
}  # fmt: skip


def owner() -> str:
    from sqlalchemy import select

    with write_session() as session:
        return session.scalar(select(User.id))


def add_video(title="A talk", **change) -> str:
    values = {
        "user_id": change.pop("user_id", None) or owner(), "platform": "youtube", "source_id": title,
        "source_url": "https://www.youtube.com/watch?v=R3No-fFeiKs", "title": title,
        "channel": "Vedanta Society", "duration_sec": 100, "status": "ready",
    }  # fmt: skip
    with write_session() as session:
        video = Video(**{**values, **change})
        session.add(video)
        session.flush()
        return video.id


def add_file(video_id: str, kind: str, origin: str, used_at: int = 1, size: int = 1024, **more):
    """An artifact whose file really exists. `size` is what the row claims."""
    with write_session() as session:
        row = MediaArtifact(
            user_id=session.get_one(Video, video_id).user_id, video_id=video_id, kind=kind,
            origin=origin, mime_type="audio/mp4", file_path="", sha256="x", size_bytes=size,
            duration_ms=80_000, last_accessed_at=used_at, pacing_json={}, time_map_json=MAP, **more,
        )  # fmt: skip
        session.add(row)
        session.flush()
        row.file_path = f"artifacts/{row.id}.m4a"
        path = media.get_settings().media_dir / row.file_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(bytes(range(256)) * 4)
        return row.id


def on_disk(artifact_id: str) -> bool:
    return Path(media.get_settings().media_dir / f"artifacts/{artifact_id}.m4a").is_file()


def add_transcript(video_id: str, words=None, approx=False) -> None:
    with write_session() as session:
        session.add(
            Transcript(
                video_id=video_id, job_id="j", engine="captions", timestamps_approx=approx,
                segments=[{"start": 0, "end": 40}, {"start": 50, "end": 100}],
                scripts={"codemix": ["First words.", "Second words."]}, words=words,
            )
        )  # fmt: skip
