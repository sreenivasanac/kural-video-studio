"""The paced sound: one unbroken run of samples, however many cuts the plan has."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import IO

from lucid_pacing.config import CHUNK_SEC, FPS, SAMPLE_RATE
from lucid_pacing.ffmpeg import Tick, filter_flag, run
from lucid_pacing.planner import Segment

PER_FRAME = SAMPLE_RATE // FPS  # whole samples in one frame of video, so both cut at one instant
MAX_PARTS = 64  # parts in one ffmpeg run
FADE_SEC = 0.004  # hides the click where two cut ends meet
MARGIN_SEC = 0.5


def _groups(segments: list[Segment]) -> Iterator[list[Segment]]:
    group: list[Segment] = []
    for segment in segments:
        if group and (len(group) == MAX_PARTS or segment.out_end - group[0].out_start > CHUNK_SEC):
            yield group
            group = []
        group.append(segment)
    if group:
        yield group


def _filter(group: list[Segment], begin: float) -> str:
    """Each part is stretched, then padded or trimmed to its exact number of samples."""
    count = len(group)
    lines = [
        f"[0:a:0]aresample={SAMPLE_RATE}:async=1:first_pts=0,asplit={count}"
        + "".join(f"[i{n}]" for n in range(count))
    ]
    for n, part in enumerate(group):
        samples = (part.last_frame - part.first_frame) * PER_FRAME
        steps = [f"atrim=start={part.src_start - begin:.6f}:end={part.src_end - begin:.6f}"]
        steps.append("asetpts=PTS-STARTPTS")
        if abs(part.rate - 1) > 1e-4:
            steps.append(f"atempo={min(max(part.rate, 0.5), 100):.6f}")
        length = samples / SAMPLE_RATE
        if n and group[n - 1].src_end < part.src_start:
            steps.append(f"afade=t=in:d={FADE_SEC}")
        if n + 1 < count and part.src_end < group[n + 1].src_start:
            steps.append(f"afade=t=out:st={max(0, length - FADE_SEC):.6f}:d={FADE_SEC}")
        steps += [f"apad=whole_len={samples}", f"atrim=end_sample={samples}"]
        lines.append(f"[i{n}]{','.join(steps)}[o{n}]")
    joined = "".join(f"[o{n}]" for n in range(count))
    lines.append(f"{joined}concat=n={count}:v=0:a=1[out]")
    return ";\n".join(lines)


def write_paced(
    source: Path, segments: list[Segment], channels: int, scratch: Path, sink: IO[bytes], tick: Tick
) -> None:
    """Send the paced sound to `sink` as raw 16-bit samples, a few minutes at a time."""
    script, piece = scratch / "sound.txt", scratch / "sound.pcm"
    total = segments[-1].out_end
    for group in _groups(segments):
        begin = max(0.0, group[0].src_start - MARGIN_SEC)
        script.write_text(_filter(group, begin))
        done, length = group[0].out_start, group[-1].out_end - group[0].out_start
        run(
            ["-ss", f"{begin:.6f}", "-t", f"{group[-1].src_end - begin + MARGIN_SEC:.6f}",
             "-i", f"file:{source}", filter_flag(), str(script), "-map", "[out]",
             "-ac", str(channels), "-ar", str(SAMPLE_RATE), "-f", "s16le", str(piece)],
            length,
            lambda share, done=done, length=length: tick((done + share * length) / total),
        )  # fmt: skip
        with piece.open("rb") as samples:
            shutil.copyfileobj(samples, sink, 1024 * 1024)
        piece.unlink()
        tick((done + length) / total)
