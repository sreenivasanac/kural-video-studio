"""Which parts of a talk are kept, how fast each plays, and where every moment ends up.

Times are seconds. Every part ends on a step of 1/30 s in the finished file, so sound and picture
are cut at the same instant and can't drift apart, however long the talk is.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from typing import Any

from lucid_pacing.config import FPS, PacingConfig

SLIVER_SEC = 0.1  # a part shorter than this joins the one before it

Span = tuple[float, float]


@dataclass(frozen=True)
class Segment:
    src_start: float
    src_end: float
    first_frame: int
    last_frame: int  # exclusive

    @property
    def out_start(self) -> float:
        return self.first_frame / FPS

    @property
    def out_end(self) -> float:
        return self.last_frame / FPS

    @property
    def rate(self) -> float:
        return (self.src_end - self.src_start) / (self.out_end - self.out_start)


def _spans(pairs: list[Any]) -> list[Span]:
    return [(a / 1000, b / 1000) for a, b in pairs]


def cuts(silence_map: dict[str, Any] | None, config: PacingConfig) -> list[Span]:
    """The middle of each pause that is long enough, leaving half a breath on both sides."""
    if not silence_map:
        return []
    kept = config.kept_breath_sec
    protected = _spans(silence_map["protected"]) if config.keep_music else []
    found = []
    for start, end in _spans(silence_map["pauses"]):
        if end - start < max(config.pause_threshold_sec, kept + 1 / FPS):
            continue
        if any(start < b and end > a for a, b in protected):
            continue
        found.append((start + kept / 2, end - kept / 2))
    return found


def plan(
    duration: float, silence_map: dict[str, Any] | None, config: PacingConfig
) -> list[Segment]:
    begin = config.chapter_start_sec or 0
    until = duration if config.chapter_end_sec is None else min(config.chapter_end_sec, duration)
    if until <= begin:
        # Never the whole talk instead: a part is often all that someone meant to publish.
        raise ValueError(f"Nothing from {begin} to {until} s in a talk of {duration} s")

    kept: list[Span] = []
    at = begin
    for start, end in cuts(silence_map, config):
        if end <= at or start >= until:
            continue
        if start > at:
            kept.append((at, start))
        at = end
    if at < until:
        kept.append((at, until))

    # Music plays at its own speed, so a part is split where music starts or stops.
    protected = _spans(silence_map["protected"]) if silence_map and config.keep_music else []
    edges = sorted({edge for span in protected for edge in span})
    segments: list[Segment] = []
    exact = 0.0  # unrounded, so rounding to frames never adds up
    for start, end in kept:
        pieces: list[tuple[float, float, float]] = []
        points = [start, *(e for e in edges if start < e < end), end]
        for a, b in zip(points, points[1:], strict=False):
            middle = (a + b) / 2
            speed = 1.0 if any(p <= middle < q for p, q in protected) else config.speech_speed
            if pieces and (b - a < SLIVER_SEC or pieces[-1][2] == speed):
                pieces[-1] = (pieces[-1][0], b, pieces[-1][2])
            else:
                pieces.append((a, b, speed))
        for a, b, speed in pieces:
            first = round(exact * FPS)
            exact += (b - a) / speed
            last = round(exact * FPS)
            if last > first:
                segments.append(Segment(a, b, first, last))
    return segments


def time_map(duration: float, segments: list[Segment]) -> dict[str, Any]:
    ms = lambda sec: round(sec * 1000, 3)  # noqa: E731
    return {
        "source_duration_ms": round(duration * 1000),
        "output_duration_ms": round(segments[-1].out_end * 1000) if segments else 0,
        "segments": [
            {
                "src_start_ms": ms(s.src_start),
                "src_end_ms": ms(s.src_end),
                "out_start_ms": ms(s.out_start),
                "out_end_ms": ms(s.out_end),
                "rate": round(s.rate, 6),
            }
            for s in segments
        ],
    }


def _locate(rows: list[dict[str, Any]], at: float, key: str) -> dict[str, Any]:
    return rows[max(0, bisect_right(rows, at, key=lambda row: row[key]) - 1)]


def to_output(mapping: dict[str, Any], src_ms: float) -> float:
    """Where a moment of the talk is in the finished file. A cut moment is where the cut is."""
    row = _locate(mapping["segments"], src_ms, "src_start_ms")
    inside = min(max(src_ms, row["src_start_ms"]), row["src_end_ms"]) - row["src_start_ms"]
    return row["out_start_ms"] + inside / row["rate"]


def to_source(mapping: dict[str, Any], out_ms: float) -> float:
    row = _locate(mapping["segments"], out_ms, "out_start_ms")
    inside = min(max(out_ms, row["out_start_ms"]), row["out_end_ms"]) - row["out_start_ms"]
    return row["src_start_ms"] + inside * row["rate"]


def map_chapters(
    mapping: dict[str, Any], chapters: list[tuple[str, float]]
) -> list[tuple[str, float]]:
    """(title, ms in the talk) to (title, ms in the finished file). When only part of the talk was
    rendered, the chapter it begins in keeps its name."""
    if not mapping["segments"]:
        return []
    begin = mapping["segments"][0]["src_start_ms"]
    earlier = [name for name, at in chapters if at <= begin]
    marks = [(earlier[-1], 0.0)] if earlier else []
    marks += [
        (name, to_output(mapping, at))
        for name, at in chapters
        if at > begin and covers(mapping, at)
    ]
    return marks


def covers(mapping: dict[str, Any], src_ms: float) -> bool:
    """Whether a moment is inside the part that was rendered (cut pauses count as inside)."""
    rows = mapping["segments"]
    return bool(rows) and rows[0]["src_start_ms"] <= src_ms <= rows[-1]["src_end_ms"]
