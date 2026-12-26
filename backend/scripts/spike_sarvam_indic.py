"""Live Sarvam saaras:v4 spike on real Tanglish/Tamil & English/Sanskrit clips.

Budget guard: ~115s total audio (~$0.01 USD), strictly capped under $0.10.
Never prints secret values. Cleans up /tmp/kural_sarvam_spike/ unless --keep is passed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kural_core.asr import ASROptions, SarvamSaarasV4Adapter
from kural_core.config import get_settings
from kural_core.contracts import MediaRef
from kural_core.seed import ADVAITA_VEDANTA_TERMS, VAISHNAVA_TAMIL_TERMS

SPIKE_DIR = Path("/tmp/kural_sarvam_spike")
HARD_CAP_MICROS = 100_000  # $0.10

CLIPS: list[dict[str, Any]] = [
    {
        "label": "Dushyanth Sridhar — Thiruppavai 11 (Tanglish/English + Tamil)",
        "video_id": "R3No-fFeiKs",
        "start": "01:00",
        "duration_sec": 25,
        "route_expected": "rest",
        "language_code": "unknown",
        "keyterms": [str(t["term"]) for t in VAISHNAVA_TAMIL_TERMS],
    },
    {
        "label": "Dushyanth Sridhar — Thiruppavai Day 1 (Tamil Upanyasam)",
        "video_id": "G320aawWnH4",
        "start": "02:00",
        "duration_sec": 45,
        "route_expected": "batch",
        "language_code": "ta-IN",
        "keyterms": [str(t["term"]) for t in VAISHNAVA_TAMIL_TERMS],
    },
    {
        "label": "Swami Sarvapriyananda — Drig Drishya Viveka 1 (English + Sanskrit)",
        "video_id": "kRVveygyTfw",
        "start": "05:00",
        "duration_sec": 45,
        "route_expected": "batch",
        "language_code": "en-IN",
        "keyterms": [str(t["term"]) for t in ADVAITA_VEDANTA_TERMS],
    },
]


def _start_to_end(start_mmss: str, duration_sec: int) -> str:
    mm, ss = [int(x) for x in start_mmss.split(":")]
    end_total = mm * 60 + ss + duration_sec
    return f"{end_total // 60:02d}:{end_total % 60:02d}"


def _extract_clip_wav(video_id: str, start: str, duration_sec: int, out_dir: Path) -> Path:
    out_wav = out_dir / f"{video_id}_{duration_sec}s.wav"
    if out_wav.exists() and out_wav.stat().st_size > 10_000:
        return out_wav

    end = _start_to_end(start, duration_sec)
    url = f"https://www.youtube.com/watch?v={video_id}"
    raw_stem = out_dir / f"{video_id}_raw"

    cmd = [
        "yt-dlp",
        "-f",
        "bestaudio[ext=m4a]/bestaudio",
        "--download-sections",
        f"*{start}-{end}",
        "--force-keyframes-at-cuts",
        "--no-playlist",
        "--no-warnings",
        "-o",
        f"{raw_stem}.%(ext)s",
        url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if res.returncode != 0:
        raise RuntimeError(f"yt-dlp failed for {video_id}: {res.stderr.strip()}")

    matches = sorted(out_dir.glob(f"{video_id}_raw.*"))
    if not matches:
        raise RuntimeError(f"No downloaded audio file for {video_id}")
    raw_audio = matches[0]

    ff = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(raw_audio),
            "-t",
            str(duration_sec),
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(out_wav),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if ff.returncode != 0:
        raise RuntimeError(f"ffmpeg failed for {video_id}: {ff.stderr.strip()}")
    return out_wav


def _script_counts(text: str) -> dict[str, int]:
    tamil = sum(1 for ch in text if "\u0B80" <= ch <= "\u0BFF")
    devanagari = sum(1 for ch in text if "\u0900" <= ch <= "\u097F")
    latin = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    return {"latin": latin, "tamil": tamil, "devanagari": devanagari}


async def _run_spike(keep: bool) -> dict[str, Any]:
    settings = get_settings()
    if not settings.sarvam_api_key:
        raise RuntimeError("SARVAM_API_KEY is missing from .env")

    SPIKE_DIR.mkdir(parents=True, exist_ok=True)
    probe_adapter = SarvamSaarasV4Adapter(api_key=settings.sarvam_api_key)
    total_est = sum(
        probe_adapter.estimate_cost_micros(
            int(c["duration_sec"]),
            ASROptions(mode="codemix", language_code=c["language_code"], keyterms=c["keyterms"]),
        )
        for c in CLIPS
    )
    if total_est > HARD_CAP_MICROS:
        raise RuntimeError(
            f"Estimated spike cost ${total_est / 1e6:.4f} exceeds hard cap ${HARD_CAP_MICROS / 1e6:.2f}"
        )

    results: list[dict[str, Any]] = []
    captured_payloads: list[dict[str, Any]] = []

    async def _log_response(resp: httpx.Response) -> None:
        if resp.status_code >= 400:
            body = await resp.aread()
            captured_payloads.append(
                {
                    "url": str(resp.request.url).split("?")[0],
                    "status": resp.status_code,
                    "error_body": body.decode("utf-8", errors="replace")[:800],
                }
            )
        elif str(resp.request.url).split("?")[0] == SarvamSaarasV4Adapter.REST_URL or (
            "blob.core" in str(resp.request.url) and resp.request.method == "GET"
        ) or (
            resp.request.method == "GET" and "/speech-to-text/job/v1/" in str(resp.request.url)
        ):
            raw = await resp.aread()
            try:
                parsed = json.loads(raw.decode("utf-8", errors="replace"))
                if isinstance(parsed, dict):
                    captured_payloads.append(
                        {
                            "url": str(resp.request.url).split("?")[0],
                            "status": resp.status_code,
                            "keys": sorted(parsed.keys()),
                            "sample": {
                                k: (
                                    f"<list len={len(v)}>"
                                    if isinstance(v, list)
                                    else (f"<dict keys={sorted(v.keys())}>" if isinstance(v, dict) else str(v)[:120])
                                )
                                for k, v in parsed.items()
                            },
                        }
                    )
            except Exception:
                pass

    try:
        async with httpx.AsyncClient(
            timeout=90.0, event_hooks={"response": [_log_response]}
        ) as client:
            adapter = SarvamSaarasV4Adapter(
                api_key=settings.sarvam_api_key,
                client=client,
                timeout_sec=90.0,
                poll_interval_sec=2.0,
                max_wait_sec=180.0,
            )

            for clip in CLIPS:
                captured_payloads.clear()
                wav_path = _extract_clip_wav(
                    clip["video_id"], clip["start"], int(clip["duration_sec"]), SPIKE_DIR
                )
                opts = ASROptions(
                    mode="codemix",
                    language_code=clip["language_code"],
                    keyterms=clip["keyterms"],
                    diarize=False,
                )
                t0 = time.perf_counter()
                error: str | None = None
                entry: dict[str, Any] = {
                    "label": clip["label"],
                    "video_id": clip["video_id"],
                    "start": clip["start"],
                    "duration_sec": clip["duration_sec"],
                    "wav_bytes": wav_path.stat().st_size,
                    "route_expected": clip["route_expected"],
                }
                try:
                    draft = await adapter.transcribe(
                        MediaRef(
                            video_id=clip["video_id"],
                            local_path=str(wav_path),
                            duration_sec=int(clip["duration_sec"]),
                            mime_type="audio/wav",
                        ),
                        opts,
                    )
                    latency_s = round(time.perf_counter() - t0, 2)
                    full_text = " ".join(s.text_codemix for s in draft.segments).strip()
                    lower_text = full_text.lower()
                    matched_terms = [
                        t for t in clip["keyterms"][:50] if t.lower() in lower_text
                    ]
                    entry.update(
                        {
                            "ok": True,
                            "latency_s": latency_s,
                            "route": draft.metadata.get("route"),
                            "job_id": draft.metadata.get("job_id"),
                            "language_code": draft.language_code,
                            "timestamp_granularity": draft.timestamp_granularity,
                            "segments_count": len(draft.segments),
                            "total_words": draft.metadata.get("total_words"),
                            "timed_words": draft.metadata.get("timed_words"),
                            "null_words": draft.metadata.get("null_words"),
                            "raw_keys": draft.metadata.get("raw_keys"),
                            "est_cost_usd": round(draft.cost_usd_micros / 1_000_000, 6),
                            "script_counts": _script_counts(full_text),
                            "keyterms_matched": matched_terms,
                            "transcript_excerpt": full_text[:500],
                        }
                    )
                except Exception as exc:  # noqa: BLE001
                    error = str(exc)
                    entry.update(
                        {
                            "ok": False,
                            "latency_s": round(time.perf_counter() - t0, 2),
                            "error": error,
                        }
                    )
                entry["http_trace"] = list(captured_payloads)
                results.append(entry)
    finally:
        if not keep and SPIKE_DIR.exists():
            shutil.rmtree(SPIKE_DIR, ignore_errors=True)

    return {
        "total_estimated_cost_usd": round(total_est / 1_000_000, 6),
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--out", type=str, default="")
    args = parser.parse_args()
    summary = asyncio.run(_run_spike(keep=args.keep))
    text = json.dumps(summary, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
