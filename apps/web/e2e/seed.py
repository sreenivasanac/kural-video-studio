"""Fill a throwaway database for the browser tests: `uv run python seed.py` with LUCID_DB_PATH set.
`seed.py read VIDEO_ID` instead gives an uploaded file a transcript and summary, as if a model had read it.

The three homepage talks become library videos, plus one video for each state that is hard to
reach on purpose (failed, embedding off, a post on X, worst-case text). Nothing here is paid for.
"""

import json
import sys
import time
from pathlib import Path

from lucid_api.security import bootstrap_owner
from lucid_core import analysis
from lucid_core.config import get_settings
from lucid_core.db import migrate, write_session
from lucid_core.models import Analysis, Job, Transcript, User, Video, now

TALKS = json.loads(
    (Path(__file__).resolve().parents[3] / "backend/lucid_api/showcase_data.json").read_text()
)["videos"]
MODEL = "anthropic:claude-haiku-5-5"
# Real public videos, so that every thumbnail loads.
SOURCES = {
    "embed-off": "aircAruvnKk", "worst-case": "jNQXAC9IVRw", "private": "dQw4w9WgXcQ", "blocked": "M7lc1UVf-VE",
    "no-key": "9bZkp7q19f0", "no-speech": "kqtD5dpn9C8", "working": "ScMzIvxBSi4",
    "unwritten": "YE7VzlLtp-4",
}  # fmt: skip


def add(session, owner, video_id, talk=None, **fields):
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
            video_id=video_id, job_id="seed", engine="captions", language_code="en", created_at=made,
            timestamps_approx=False, segments=said["segments"], scripts=said["scripts"], words=None,
        )  # fmt: skip
    )
    for script, lines in said["scripts"].items():
        analysis.index_text(session, video_id, script, lines)
    if video_id == "unwritten":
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
            add(session, owner, talk["video_id"], talk)
        add(session, owner, "embed-off", TALKS[2], embeddable=False)
        add(session, owner, "worst-case", WORST)
        # A reading that stopped between the transcript and the summary, with no audio to draw.
        add(session, owner, "unwritten", TALKS[2], waveform=None)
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
        add(session, owner, "working", title="A video being read", status="working")
        session.add(
            Job(id="job-working", user_id=owner, video_id="working", kind="ingest", status="running",
                progress_pct=40, stage_label="Listening to the talk", claimed_by="nobody", lease_expires_at=int(time.time()) + 86400)  # fmt: skip
        )
    print("Seeded", get_settings().db_path)


def read(video_id):
    """What a successful reading leaves behind for a 40-second film."""
    lines = ["This is where it opens.", "And this is said at thirty seconds."]
    summary = {
        "tldr": "A short film.",
        "summary": [{"start": 0, "text": lines[0]}, {"start": 30, "text": lines[1]}],
        "chapters": [{"start": 0, "title": "Opening"}, {"start": 30, "title": "Later"}],
    }
    with write_session() as session:
        session.query(Job).filter_by(video_id=video_id).update({"status": "done", "error_code": None, "error_message": None})
        video = session.get(Video, video_id)
        video.status, video.error_code, video.error_message = "ready", None, None
        session.add(
            Transcript(
                video_id=video_id, job_id="seed", engine="gemini", language_code="en", created_at=now(),
                timestamps_approx=False, segments=[{"start": 0, "end": 20}, {"start": 30, "end": 39}],
                scripts={"codemix": lines}, words=None,
            )  # fmt: skip
        )
        for kind, variant, payload in [("summary", "", summary), ("insights", "insightful", TALKS[2]["insights"]["insightful"])]:
            session.add(
                Analysis(
                    video_id=video_id, kind=kind, variant=variant, model_id=MODEL, payload=payload,
                    cost_micro_usd=0, created_at=now(),
                )  # fmt: skip
            )


if sys.argv[1:2] == ["read"]:
    read(sys.argv[2])
else:
    main()
