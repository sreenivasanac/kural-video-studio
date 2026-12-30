"""Car audio: the paced sound at podcast loudness (-16 LUFS), with chapters.

ffmpeg's `loudnorm` quietly switches to riding the volume when a quiet talk has loud peaks, and then
misses the target. So the room above the peaks is worked out first: with enough of it loudnorm
applies one steady gain, without it the same gain goes through a true-peak limiter. It can switch for
other reasons too, so what it says it did is checked.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lucid_pacing.audio import write_paced
from lucid_pacing.config import (
    CAR_BITRATE,
    LUFS_TOLERANCE,
    MAX_TP,
    SAMPLE_RATE,
    TARGET_LUFS,
    TARGET_TP,
)
from lucid_pacing.ffmpeg import RenderError, Tick, run
from lucid_pacing.planner import Segment, map_chapters, time_map

SILENT_LUFS = -70.0  # what the meter reads when there is nothing to hear
OVERSAMPLE = SAMPLE_RATE * 4  # so the limiter sees the peaks between samples
RAW = ["-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "1"]


@dataclass(frozen=True)
class Loudness:
    lufs: float
    true_peak: float


@dataclass(frozen=True)
class CarAudio:
    loudness: Loudness
    report: dict[str, Any]
    """Every measurement taken, kept with the job for checking a file by ear against numbers."""


def _loudnorm(options: str, args: list[str], length: float, tick: Tick, out: list[str]) -> dict:
    found = run(
        ["-v", "info", "-nostats", *args,
         "-af", f"loudnorm=I={TARGET_LUFS}:TP={TARGET_TP}:{options}print_format=json", *out],
        length, tick,
    )  # fmt: skip
    return json.loads(found[found.rindex("{") : found.rindex("}") + 1])


def measure(path: Path, length: float, tick: Tick) -> Loudness:
    """Read the finished file with a different meter than the one that set its loudness."""
    found = run(
        ["-v", "info", "-nostats", "-i", f"file:{path}", "-af", "ebur128=peak=true",
         "-f", "null", "-"],
        length, tick,
    )  # fmt: skip
    summary = found[found.rindex("Summary:") :]
    levels = re.findall(r"\b(?:I|Peak):\s+(-?[\d.]+|-?inf) (?:LUFS|dBFS)", summary)
    return Loudness(float(levels[0]), float(levels[-1]))


def _good(found: Loudness) -> bool:
    return abs(found.lufs - TARGET_LUFS) <= LUFS_TOLERANCE and found.true_peak <= MAX_TP


def _escape(text: str) -> str:
    return re.sub(r"([=;#\\\n])", r"\\\1", text)


def _metadata(title: str, chapters: list[tuple[str, float]], mapping: dict[str, Any]) -> str:
    """Chapters as ffmpeg's metadata format, at the times they have in the paced file."""
    lines = [";FFMETADATA1", f"title={_escape(title)}"]
    marks = map_chapters(mapping, chapters)
    ends = [*(at for _, at in marks[1:]), mapping["output_duration_ms"]][: len(marks)]
    for (name, start), end in zip(marks, ends, strict=True):
        if end > start:
            lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={round(start)}", f"END={round(end)}"]
            lines.append(f"title={_escape(name)}")
    return "\n".join(lines) + "\n"


def render_m4a(
    source: Path,
    segments: list[Segment],
    scratch: Path,
    target: Path,
    tick: Tick,
    title: str = "",
    chapters: list[tuple[str, float]] | None = None,
) -> CarAudio:
    if not segments:
        raise RenderError("Nothing is left to render")
    length = segments[-1].out_end
    pcm, metadata = scratch / "paced.pcm", scratch / "chapters.txt"
    with pcm.open("wb") as sink:
        write_paced(source, segments, 1, scratch, sink, lambda s: tick(s * 0.6))
    metadata.write_text(_metadata(title, chapters or [], time_map(segments[-1].src_end, segments)))

    raw = [*RAW, "-i", str(pcm)]
    first = _loudnorm(
        "LRA=11:", raw, length, lambda s: tick(0.6 + s * 0.1), ["-f", "null", "-"]
    )  # fmt: skip
    if first["input_i"] == "-inf" or float(first["input_i"]) <= SILENT_LUFS:
        raise RenderError("This talk has no sound to render")
    gain = TARGET_LUFS - float(first["input_i"])
    encode = ["-i", str(metadata), "-map", "0:a", "-map_metadata", "1", "-map_chapters", "1",
              "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "aac", "-profile:a", "aac_low",
              "-b:a", CAR_BITRATE, "-movflags", "+faststart", str(target)]  # fmt: skip

    def limited(gain: float, ceiling: float) -> None:
        chain = (
            f"volume={gain:.3f}dB,aresample={OVERSAMPLE},"
            f"alimiter=limit={10 ** (ceiling / 20):.6f}:attack=5:release=50:level=false"
        )
        run([*raw, *encode[:2], "-af", chain, *encode[2:]], length, lambda s: tick(0.7 + s * 0.15))

    report: dict[str, Any] = {"pass_1": first}
    if float(first["input_tp"]) + gain <= TARGET_TP:
        measured = (
            f"LRA={max(11.0, min(50.0, float(first['input_lra']))):g}:linear=true:"
            f"measured_I={first['input_i']}:measured_TP={first['input_tp']}:"
            f"measured_LRA={first['input_lra']}:measured_thresh={first['input_thresh']}:"
            f"offset={first['target_offset']}:"
        )
        second = _loudnorm(
            measured, [*raw, *encode[:2]], length, lambda s: tick(0.7 + s * 0.15), encode[2:]
        )
        report |= {"method": "loudnorm", "pass_2": second}
    if report.get("pass_2", {}).get("normalization_type") != "linear":
        report |= {"method": "gain_and_limiter", "gain_db": round(gain, 2)}
        limited(gain, TARGET_TP)
    found = measure(target, length, lambda s: tick(0.85 + s * 0.15))
    report["verified"] = [vars(found)]
    if not _good(found):
        # Encoding or limiting moved it. One corrected try, then it is an honest failure.
        over = max(0.0, found.true_peak - MAX_TP)
        limited(gain + TARGET_LUFS - found.lufs, TARGET_TP - over)
        found = measure(target, length, lambda s: tick(0.85 + s * 0.15))
        report["verified"].append(vars(found))
        if not _good(found):
            raise RenderError(f"The sound came out at {found.lufs} LUFS, {found.true_peak} dBTP")
    pcm.unlink()
    return CarAudio(found, report)
