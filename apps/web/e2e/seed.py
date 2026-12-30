"""Fill a throwaway database for the browser tests: `uv run python seed.py` with LUCID_DB_PATH set.

The three homepage talks become library videos, plus one video for each state that is hard to
reach on purpose (failed, embedding off, a post on X, worst-case text). `paced` and `unpaced` are a
real minute of speech with known pauses, and the files of `paced` are made by the real renderer.
Nothing here is paid for.
"""

import json
import subprocess
import tempfile
import time
from pathlib import Path

from lucid_api.security import bootstrap_owner
from lucid_core import analysis, jobs, media, pipeline, renders, rss
from lucid_core.config import get_settings
from lucid_core.db import migrate, write_session
from lucid_core.models import Analysis, Job, MediaArtifact, Transcript, User, Video, now

TALKS = json.loads(
    (Path(__file__).resolve().parents[3] / "backend/lucid_api/showcase_data.json").read_text()
)["videos"]
MODEL = "anthropic:claude-haiku-5-5"
# Real public videos, so that every thumbnail loads.
SOURCES = {
    "embed-off": "aircAruvnKk", "worst-case": "jNQXAC9IVRw", "private": "dQw4w9WgXcQ", "blocked": "M7lc1UVf-VE",
    "no-key": "9bZkp7q19f0", "no-speech": "kqtD5dpn9C8", "working": "ScMzIvxBSi4",
    "unwritten": "YE7VzlLtp-4", "half-read": "LXb3EKWsInQ",
}  # fmt: skip
# `half-read` is finished by a test; `unwritten` stays as it is for the screenshots.
HALF_READ = ("unwritten", "half-read")


def add(session, owner, video_id, talk=None, approx=False, **fields):
    made = now() - len(session.new) * 60
    values = {
        "id": video_id, "user_id": owner, "platform": "youtube", "source_id": SOURCES.get(video_id, video_id),
        "source_url": f"https://www.youtube.com/watch?v={SOURCES.get(video_id, video_id)}", "title": video_id, "channel": "",
        "duration_sec": 911, "embeddable": True, "status": "ready", "created_at": made,
    }  # fmt: skip
    if talk:
        values |= {
            "title": talk["label"], "channel": talk["speaker"], "duration_sec": talk["duration_sec"],
            "waveform": talk["waveform"], "native_lang": talk["native_lang"],
            "indic_mode": talk["native_lang"] is not None,
        }  # fmt: skip
    session.add(Video(**(values | fields)))
    session.flush()
    if not talk:
        return
    said = talk["transcript"]
    session.add(
        Transcript(
            video_id=video_id, job_id=f"job-{video_id}", engine="captions", language_code="en", created_at=made,
            timestamps_approx=approx, segments=said["segments"], scripts=said["scripts"], words=None,
        )  # fmt: skip
    )
    for script, lines in said["scripts"].items():
        analysis.index_text(session, video_id, script, lines)
    if video_id in HALF_READ:
        # The transcript was saved, then the model failed before the overview.
        session.add(
            Job(id=f"job-{video_id}", user_id=owner, video_id=video_id, kind="ingest", status="failed", created_at=made,
                params={"engines": ["gemini-url"], "model_id": "gemini:gemini-3.5-flash-lite"},
                error_code="provider_failed", error_message="Gemini couldn't finish the request (error 500).")  # fmt: skip
        )
        return
    for kind, variant, payload in [
        ("summary", "", talk["summary"]),
        *(("insights", style, found) for style, found in talk["insights"].items()),
    ]:
        session.add(
            Analysis(
                video_id=video_id, kind=kind, variant=variant, model_id=MODEL, payload=payload,
                cost_micro_usd=0, created_at=made,
            )  # fmt: skip
        )


YOUTUBE_MAP = {
    "source": "vad", "music_analyzed": True, "min_pause_sec": 0.15, "protected": [],
    "pauses": [[8_000, 12_000], [14_000, 14_600], [30_000, 34_000]],
}  # fmt: skip
SPEECH = Path(__file__).resolve().parents[1] / "public/samples/original.mp3"


def film(folder: Path) -> Path:
    """58 seconds of speech, silent from 10 to 14 s, from 24 to 24.8 s and from 34.8 to 38 s."""
    parts = [("0:10", 4), ("10:20", 0.8), ("20:30", 3.2), ("0:20", 0)]
    chains = [
        f"[1:a]atrim={cut},asetpts=PTS-STARTPTS,apad=pad_dur={quiet}[a{i}]"
        for i, (cut, quiet) in enumerate(parts)
    ]
    chains.append("".join(f"[a{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1[a]")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=58", "-i", SPEECH,
         "-filter_complex", ";".join(chains), "-map", "0:v", "-map", "[a]", "-t", "58", "-c:v", "libx264",
         "-preset", "ultrafast", "-crf", "35", "-pix_fmt", "yuv420p", "-c:a", "aac", folder / "film.mp4"],
        check=True,
    )  # fmt: skip
    return folder / "film.mp4"


def minute(talk):
    """A talk's excerpt moved to the film's start, its first line in Tamil letters, with chapters that fit."""
    said = talk["transcript"]
    first = int(said["segments"][0]["start"])
    segments = [{**s, "start": s["start"] - first, "end": s["end"] - first} for s in said["segments"]]
    spoken = [said["scripts"]["native"][0], *said["scripts"]["codemix"][1:]]
    chapters = [(0, "The verse"), (16, "The cattle"), (40, "The friend")]
    return {
        **talk, "label": "Tiruppavai, a minute of verse 11", "duration_sec": 58,
        "transcript": {"segments": segments, "scripts": {**said["scripts"], "codemix": spoken}},
        "summary": {**talk["summary"], "summary": [row for row in talk["summary"]["summary"] if row["start"] < 56],
                    "chapters": [{"start": start, "title": title} for start, title in chapters]},
    }  # fmt: skip


def add_films(owner):
    with tempfile.TemporaryDirectory() as folder:
        original = film(Path(folder))
        for video_id in ("paced", "unpaced"):
            copy = Path(folder) / f"{video_id}.mp4"
            copy.write_bytes(original.read_bytes())
            with write_session() as session:
                add(session, owner, video_id, minute(TALKS[0]), platform="upload", source_url=None, waveform=None)  # fmt: skip
                media.record_artifact(session, owner, video_id, media.prepare_artifact(copy), "upload")
    for kind in ("pace_mp4", "car_m4a"):
        renders.start("paced", kind)
        pipeline.run_job(jobs.claim("seed", jobs.MEDIA), "seed")
    with write_session() as session:
        assert session.query(MediaArtifact).filter_by(video_id="paced").count() == 3, "a render failed"
    assert rss.link(owner)


LONG = "பிரம்மஸூத்திரபாஷ்யவியாக்கியானமஹாஸபை" * 3
WORST = {
    **TALKS[0],
    "label": f"{LONG} and a very long English title that keeps going well past two lines on a phone " * 2,
    "speaker": "averylongchannelnamewithoutanyspaces" * 3,
    "summary": {
        **TALKS[0]["summary"],
        "tldr": LONG + " " + "unbroken" * 30,
        "summary": [{"start": 90000, "text": "word" * 60}, {"start": 90010, "text": LONG}],
        "chapters": [{"start": 0, "title": "chapter" * 12}, {"start": 400, "title": LONG}],
    },
}


def main():
    migrate()
    bootstrap_owner()
    with write_session() as session:
        owner = session.query(User).one().id
        for talk in TALKS:
            # One was read by Gemini, whose times run on without gaps. One has had its pauses found.
            found = YOUTUBE_MAP if talk is TALKS[2] else None
            add(session, owner, talk["video_id"], talk, approx=talk is TALKS[0], silence_map=found)
        add(session, owner, "embed-off", TALKS[2], embeddable=False)
        add(session, owner, "worst-case", WORST)
        # A reading that stopped between the transcript and the summary, with no audio to draw.
        for video_id in HALF_READ:
            add(session, owner, video_id, TALKS[2], waveform=None)
        add(session, owner, "on-x", TALKS[2], platform="x", source_id="2128098883616075968",
            source_url="https://x.com/pranvtwt/status/2128098883616075968")  # fmt: skip
        failures = {
            "private": ("private", "This video is private."),
            "blocked": ("blocked", "YouTube blocked this server from downloading the video."),
            "no-key": ("missing_key", "Add your Gemini key in Settings to use this."),
            "no-speech": ("no_speech", "Lucid couldn't hear any speech in this video."),
        }
        for video_id, (code, message) in failures.items():
            add(session, owner, video_id, title=f"A {video_id} video", status="failed",
                error_code=code, error_message=message)  # fmt: skip
        # Lucid couldn't fetch it, so it has no transcript, file or length.
        add(session, owner, "x-blocked", title="A post Lucid couldn't open", platform="x", source_id="2136144985380864079",
            source_url="https://x.com/GoogleDeepMind/status/2136144985380864079", duration_sec=0, status="failed",
            error_code="blocked", error_message="X blocked this server from downloading the video.")  # fmt: skip
        add(session, owner, "working", title="A video being read", status="working")
        session.add(
            Job(id="job-working", user_id=owner, video_id="working", kind="ingest", status="running",
                progress_pct=40, stage_label="Listening to the talk", claimed_by="nobody", lease_expires_at=int(time.time()) + 86400)  # fmt: skip
        )
    add_films(owner)
    print("Seeded", get_settings().db_path)


main()
