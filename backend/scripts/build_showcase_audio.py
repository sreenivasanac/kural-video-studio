"""Rebuild the homepage's listening samples: `uv run python scripts/build_showcase_audio.py CACHE_DIR`.

Run build_showcase_data.py first with the same CACHE_DIR: it downloads the talk and writes the
transcript this reads. Writes MP3 files to apps/web/public/samples and records where each came from
in showcase_data.json. Costs nothing: the cuts are made here, and the voice uses Fish Audio's free model.
This is a sample only, not the Natural Pace feature.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pysilero_vad import SileroVoiceActivityDetector

from lucid_core import http, media
from lucid_core.keys import require_key

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "apps/web/public/samples"
DATA = ROOT / "backend/lucid_api/showcase_data.json"
VIDEO, START, END = "R3No-fFeiKs", 60, 90
RATE = 16_000
SPEECH = 0.5  # the detector's probability above which a 32 ms slice is speech
PAUSE_SEC = 0.35  # silences longer than this are shortened
KEEP_SEC = 0.2  # to this
TEMPO = 1.15
FISH_MODEL = "s3-pro-free"
FISH_VOICE = "933563129e564b19a115bedd57b7406a"
SPOKEN_LINE = 1  # which line of the excerpt the AI voice reads


def ffmpeg(*args: str) -> bytes:
    return subprocess.run(
        ["ffmpeg", "-v", "error", "-nostdin", "-y", *args], check=True, capture_output=True
    ).stdout


def kept_ranges(clip: Path) -> list[tuple[float, float]]:
    """The parts of the clip to keep: everything except the middle of each long silence."""
    pcm = ffmpeg("-i", str(clip), "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-")
    detector = SileroVoiceActivityDetector()
    slice_sec = detector.chunk_samples() / RATE
    speech = [p >= SPEECH for p in detector.process_chunks(pcm)]
    ranges, keep_from, silent_from = [], 0.0, None
    for i, talking in enumerate([*speech, True]):
        now = i * slice_sec
        if not talking:
            silent_from = now if silent_from is None else silent_from
            continue
        if silent_from is not None and now - silent_from > PAUSE_SEC:
            ranges.append((keep_from, silent_from + KEEP_SEC / 2))
            keep_from = now - KEEP_SEC / 2
        silent_from = None
    return [*ranges, (keep_from, len(speech) * slice_sec)]


def describe(file: Path) -> dict[str, Any]:
    length = ffprobe_seconds(file)
    return {"src": f"/samples/{file.name}", "duration_ms": round(length * 1000)}


def ffprobe_seconds(file: Path) -> float:
    return float(
        subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(file)],
            check=True, capture_output=True, text=True,
        ).stdout
    )  # fmt: skip


def main() -> None:
    source = next((Path(sys.argv[1]) / VIDEO).glob("source.*"))
    SAMPLES.mkdir(parents=True, exist_ok=True)
    original, paced, voice = (SAMPLES / f"{n}.mp3" for n in ("original", "faster", "ai-voice"))
    mp3 = ["-ac", "1", "-b:a", "96k"]

    ffmpeg("-ss", str(START), "-t", str(END - START), "-i", str(source), "-vn", *mp3, str(original))
    ranges = kept_ranges(original)
    keep = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in ranges)
    ffmpeg(
        "-i", str(original), "-af", f"aselect='{keep}',asetpts=N/SR/TB,atempo={TEMPO}", *mp3, str(paced)
    )  # fmt: skip

    data = json.loads(DATA.read_text())
    video = next(v for v in data["videos"] if v["video_id"] == VIDEO)
    reply = http.request(
        "fish",
        "POST",
        "https://api.fish.audio/v1/tts",
        timeout=120,
        headers={"Authorization": f"Bearer {require_key('showcase', 'fish')}", "model": FISH_MODEL},
        json={
            "text": video["transcript"]["scripts"]["codemix"][SPOKEN_LINE],
            "reference_id": FISH_VOICE,
            "format": "mp3",
        },
    )
    raw = Path(sys.argv[1]) / "ai-voice.mp3"
    raw.write_bytes(reply.content)
    media.probe(raw)  # refuses anything that isn't sound
    # As loud as the speaker, so nobody reaches for the volume.
    ffmpeg("-i", str(raw), "-af", "loudnorm=I=-17:TP=-1", "-ar", "44100", *mp3, str(voice))

    video["pace"] = {
        "start_sec": START, "end_sec": END, "original": describe(original), "paced": describe(paced),
    }  # fmt: skip
    video["dub"] = {"clip": describe(voice), "voice": f"Fish Audio {FISH_MODEL}"}
    today = datetime.now(UTC).isoformat(timespec="seconds")
    video["provenance"] = [p for p in video["provenance"] if p["step"] not in ("pace", "dub")] + [
        {
            "step": "pace",
            "source": f"{START}-{END} s of the talk, {len(ranges) - 1} pauses shortened, {TEMPO}x",
            "generated_at": today,
        },
        {
            "step": "dub", "provider": "fish", "model": FISH_MODEL, "generated_at": today, "cost_micro_usd": 0,
        },
    ]  # fmt: skip
    DATA.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({"pace": video["pace"], "dub": video["dub"], "cuts": len(ranges) - 1}))


if __name__ == "__main__":
    main()
