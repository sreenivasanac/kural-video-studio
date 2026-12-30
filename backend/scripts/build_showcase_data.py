"""Rebuild the homepage's three talks: `uv run python scripts/build_showcase_data.py CACHE_DIR`.

Spends about $0.03. Each paid answer is kept in CACHE_DIR, so running it again costs nothing.
Titles and speakers are written by hand here: no YouTube API data is committed (Developer
Policies III.E.4), and comments are always fetched live by the server.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

CACHE = Path(sys.argv[1]).resolve()
CACHE.mkdir(parents=True, exist_ok=True)
os.environ["LUCID_DB_PATH"] = str(CACHE / "showcase.db")

from lucid_core import analysis, media, transcribe, ytdlp  # noqa: E402
from lucid_core.budget import Meter  # noqa: E402
from lucid_core.captions import paragraphs, parse_json3  # noqa: E402
from lucid_core.db import migrate  # noqa: E402
from lucid_core.errors import LucidError  # noqa: E402
from lucid_core.keys import require_key  # noqa: E402
from lucid_core.keyterms import keyterms  # noqa: E402
from lucid_core.llm import MODELS, complete_json, find_model  # noqa: E402

OUTPUT = Path(__file__).resolve().parents[1] / "lucid_api/showcase_data.json"
WRITER = find_model("anthropic:claude-haiku-5-5")
CONVERTER = LISTENER = MODELS[0]  # gemini-3.5-flash-lite
NOBODY = "showcase"
BUDGET_MICRO_USD = 45_000

TALKS: list[dict[str, Any]] = [
    {
        "video_id": "R3No-fFeiKs", "label": "Tiruppavai, verse 11", "speaker": "Dushyanth Sridhar",
        "language": "English with Tamil", "native_lang": "ta", "duration_sec": 911, "excerpt": (60, 105),
    },
    {
        "video_id": "kRVveygyTfw", "label": "Aparokshanubhuti, a first talk", "speaker": "Swami Sarvapriyananda",
        "language": "English with Sanskrit", "native_lang": "sa", "duration_sec": 3883, "excerpt": (2520, 2565),
    },
    {
        "video_id": "zjkBMFhNj_g", "label": "Intro to large language models", "speaker": "Andrej Karpathy",
        "language": "English", "native_lang": None, "duration_sec": 3588, "excerpt": (1200, 1245),
    },
]  # fmt: skip


class ScriptJob:
    """Stands in for a worker job: collects the cost of a transcription."""

    provider_job_id = None
    provider_state: dict[str, Any] = {}

    def __init__(self) -> None:
        self.spent = 0

    def progress(self, _percent: int, _label: str) -> None: ...

    def charge(self, micro: int) -> None:
        self.spent += micro

    def checkpoint(self, provider_job_id: str | None, state: dict[str, Any]) -> None:
        self.provider_job_id, self.provider_state = provider_job_id, state


total = 0


def step(
    name: str, provider: str, model: str, make: Callable[[], tuple[Any, int]]
) -> tuple[Any, dict[str, Any]]:
    """Run a paid step once. Returns its result and where it came from."""
    global total
    file = CACHE / f"{name}.json"
    if not file.exists():
        if total > BUDGET_MICRO_USD:
            sys.exit(f"Stopped: already spent {total} micro-USD")
        data, cost = make()
        made = {
            "step": name.split(".", 1)[1],
            "provider": provider,
            "model": model,
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "cost_micro_usd": cost,
        }
        file.write_text(json.dumps({"data": data, "made": made}, ensure_ascii=False))
    saved = json.loads(file.read_text())
    total += saved["made"]["cost_micro_usd"]
    print(f"{name}: {saved['made']['cost_micro_usd']} micro-USD")
    return saved["data"], saved["made"]


def fetch_audio(video_id: str) -> Path | None:
    """The talk's audio, or None when YouTube refuses the download (it does so by IP address, for hours)."""
    folder = CACHE / video_id
    cached = next(folder.glob("source.*"), None)
    if cached:
        return cached
    try:
        return ytdlp.download_audio(f"https://www.youtube.com/watch?v={video_id}", folder)
    except LucidError as error:
        print(f"{video_id}: no audio ({error.code}). Using the YouTube link and captions instead.")
        return None


def excerpt(talk: dict[str, Any], audio: Path | None) -> tuple[Any, int]:
    start, end = talk["excerpt"]
    job = ScriptJob()
    if talk["native_lang"] and audio:
        clip = media.speech_audio(
            audio, CACHE / f"{talk['video_id']}-excerpt.mp3", start, end - start
        )
        terms = keyterms(talk["native_lang"], [])
        result = transcribe.sarvam(require_key(NOBODY, "sarvam"), clip, end - start, terms, job)
        shift = start
    else:
        # Same call the app makes for a public YouTube link, for one 45-second window.
        url = f"https://www.youtube.com/watch?v={talk['video_id']}"
        clip = {
            "startOffset": f"{start}s",
            "endOffset": f"{end}s",
            "fps": transcribe.GEMINI_VIDEO_FPS,
        }
        parts = [{"fileData": {"fileUri": url, "mimeType": "video/mp4"}, "videoMetadata": clip}]
        parts.append({"text": transcribe.GEMINI_PROMPT.format(source="video")})
        reply = transcribe.gemini_generate(
            require_key(NOBODY, "gemini"),
            LISTENER.name,
            parts,
            transcribe.GEMINI_SCHEMA,
            4000,
            mediaResolution="MEDIA_RESOLUTION_LOW",
        )
        answer = transcribe.gemini_text(reply, LISTENER)
        job.charge(transcribe.token_cost(LISTENER.price, answer.tokens_in, answer.tokens_out))
        said = transcribe.parse_reply(answer, LISTENER)["segments"]
        segments = transcribe.window_segments(said, start, end)
        result, shift = transcribe.Result("gemini-url", "en", segments), 0
    # Short paragraphs read better in a 45-second excerpt.
    words = result.words or result.paragraphs
    lines, group = [], []
    for word in words:
        group.append(word)
        if sum(len(w["text"]) + 1 for w in group) >= 110 and word["text"].endswith(
            (".", "?", "!", ",")
        ):
            lines.append(group)
            group = []
    lines += [group] if group else []
    return [
        {
            "start": round(g[0]["start"] + shift, 1),
            "end": round(g[-1]["end"] + shift, 1),
            "text": " ".join(w["text"] for w in g),
        }
        for g in lines
    ], job.spent


def convert(lines: list[str], script: str, lang: str) -> tuple[list[str], int]:
    meter = Meter()
    return analysis.convert_lines(NOBODY, CONVERTER, lines, script, lang, meter), meter.spent


def build(talk: dict[str, Any]) -> dict[str, Any]:
    video_id = talk["video_id"]
    url = f"https://www.youtube.com/watch?v={video_id}"
    folder = CACHE / video_id
    audio = fetch_audio(video_id)
    captions = next(folder.glob("captions.*.json3"), None)
    if captions is None:
        ytdlp.captions(url, folder)
        captions = next(folder.glob("captions.*.json3"))
    words, _timed = parse_json3(captions.read_text())
    segments = paragraphs(words)
    transcript = "\n".join(f"[{int(s['start'])}] {s['text']}" for s in segments)
    starts = [s["start"] for s in segments]
    title, made = f"{talk['label']} ({talk['speaker']})", []

    def write(prompt: str, schema: dict[str, Any], tokens: int) -> tuple[Any, int]:
        return complete_json(NOBODY, WRITER, analysis.SYSTEM, prompt, schema, tokens, Meter())

    def mark(style: str) -> dict[str, Any]:
        """The insights with 2 to 4 highlights in every point."""
        meter, groups = Meter(), insights[style]["groups"]
        found, source = step(
            f"{video_id}.{style}-highlights",
            WRITER.provider,
            WRITER.name,
            lambda: (analysis.check_highlights(NOBODY, WRITER, groups, meter), meter.spent),
        )
        made.append(source)
        return {"groups": found}

    raw, source = step(
        f"{video_id}.overview",
        WRITER.provider,
        WRITER.name,
        lambda: write(
            analysis.overview_prompt(title, talk["speaker"], transcript),
            analysis.OVERVIEW,
            analysis.OVERVIEW_TOKENS,
        ),
    )
    made.append(source)
    summary, insightful = analysis.parse_overview(raw, starts)
    insights = {"insightful": insightful}
    for style in ("actionable", "study"):
        raw, source = step(
            f"{video_id}.{style}",
            WRITER.provider,
            WRITER.name,
            lambda style=style: write(
                analysis.insights_prompt(title, transcript, style, ""),
                analysis.INSIGHTS,
                analysis.INSIGHT_TOKENS,
            ),
        )
        made.append(source)
        insights[style] = {"groups": analysis._groups(raw["groups"], starts)}
    insights = {style: mark(style) for style in insights}

    engine = (
        ("sarvam", transcribe.SARVAM_MODEL)
        if talk["native_lang"] and audio
        else (LISTENER.provider, LISTENER.name)
    )
    rows, source = step(f"{video_id}.transcript", *engine, lambda: excerpt(talk, audio))
    made.append(source)
    scripts = {"codemix": [r["text"] for r in rows]}
    if talk["native_lang"]:
        for script in ("native", "translit", "english"):
            scripts[script], source = step(
                f"{video_id}.{script}",
                CONVERTER.provider,
                CONVERTER.name,
                lambda script=script: convert(scripts["codemix"], script, talk["native_lang"]),
            )
            made.append(source)

    duration = talk["duration_sec"]
    if audio is None:
        sys.exit(
            f"{video_id}: the strip is drawn from the real sound. Try again when it downloads."
        )
    wave = media.waveform(audio)
    made.append({"step": "waveform", "source": "audio"})
    start, end = talk["excerpt"]
    return {
        **{k: talk[k] for k in ("video_id", "label", "speaker", "language", "native_lang")},
        "duration_sec": duration,
        "waveform": wave,
        "summary": summary,
        "insights": insights,
        "transcript": {
            "start_sec": start, "end_sec": end,
            "segments": [{"start": r["start"], "end": r["end"]} for r in rows], "scripts": scripts,
        },
        "provenance": made,
    }  # fmt: skip


if __name__ == "__main__":
    migrate()
    old = (
        {v["video_id"]: v for v in json.loads(OUTPUT.read_text())["videos"]}
        if OUTPUT.exists()
        else {}
    )
    videos = [build(talk) for talk in TALKS]
    for video in videos:  # the audio script adds these
        before = old.get(video["video_id"], {})
        for field in ("pace", "dub"):
            if field in before:
                video[field] = before[field]
                video["provenance"] += [p for p in before["provenance"] if p["step"] == field]
    OUTPUT.write_text(json.dumps({"videos": videos}, ensure_ascii=False, indent=1) + "\n")
    print(f"Total: {total} micro-USD")
