"""Listening for the pauses in a talk, and for music and chanting that must not be hurried.

Silero VAD says where someone speaks. A gap counts as a pause only when it is also quiet: a gap
filled with a tanpura or a song is music. Music and steady chanting under or between words are found
the way radio monitoring tells music from speech: speech keeps dipping between syllables and hisses
on its consonants, music does neither (low short-time energy and high zero-crossing ratios).
"""

from __future__ import annotations

import subprocess
from array import array
from dataclasses import dataclass
from operator import mul
from pathlib import Path
from typing import Any

from lucid_pacing.config import LONG_PAUSE_SEC, MIN_PAUSE_SEC
from lucid_pacing.ffmpeg import RenderError, Tick

RATE = 16_000
SPEECH = 0.5  # the detector's probability above which a slice is speech
WINDOW = 62  # slices judged together for music: about 2 s
MUSIC_SEC = 3.0  # shorter stretches are a sung word or a bell, not music
DIPS = 0.12  # speech falls under half its mean level more often than this
HISSES = 0.06  # and crosses zero far more often than its mean in more slices than this
NO_DIPS = 0.04  # so steady that it is chanting over a drone, however much it hisses
JOIN_SEC = 1.5  # music with a shorter gap than this is one piece


@dataclass
class Slice:
    speech: bool
    level: float
    crossings: int


def listen(source: Path, duration: float, tick: Tick) -> dict[str, Any]:
    """The silence map of a file's sound, in milliseconds of the file's own clock."""
    from pysilero_vad import SileroVoiceActivityDetector

    detector = SileroVoiceActivityDetector()
    samples = detector.chunk_samples()
    process = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-nostdin", "-i", f"file:{source}", "-vn", "-af",
         f"aresample={RATE}:async=1:first_pts=0", "-ac", "1", "-f", "s16le", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    assert process.stdout
    slices: list[Slice] = []
    try:
        while len(chunk := process.stdout.read(samples * 2)) == samples * 2:
            pcm = array("h", chunk)
            signs = [x < 0 for x in pcm]
            slices.append(
                Slice(
                    detector.process_chunk(chunk) >= SPEECH,
                    (sum(map(mul, pcm, pcm)) / samples) ** 0.5,
                    sum(map(bool.__ne__, signs, signs[1:])),
                )
            )
            if len(slices) % 300 == 0:
                tick(min(1, len(slices) * samples / RATE / max(duration, 0.1)))
    finally:
        process.kill()
        process.wait()
        process.stdout.close()
    if not slices:
        raise RenderError("No sound could be read")
    return map_slices(slices, samples / RATE)


def _runs(flags: list[bool]) -> list[tuple[int, int]]:
    """Where a list is true: (first, one past the last)."""
    found, start = [], None
    for i, flag in enumerate([*flags, False]):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            found.append((start, i))
            start = None
    return found


def _percentile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * share))]


def map_slices(slices: list[Slice], step: float) -> dict[str, Any]:
    levels = [s.level for s in slices]
    spoken = [s.level for s in slices if s.speech]
    loud = _percentile(spoken or levels, 0.75)
    # The room's own noise, but never so much that soft words or a drone count as silence.
    quiet = max(min(_percentile(levels, 0.05) * 3, loud * 0.15), loud * 0.04, 1)

    protected = _music(slices, quiet, step)
    silent = [not s.speech and s.level < quiet for s in slices]
    pauses = [(a, b) for a, b in _runs(silent) if (b - a) * step >= MIN_PAUSE_SEC]
    ms = lambda i: round(i * step * 1000)  # noqa: E731
    return {
        "source": "vad",
        "music_analyzed": True,
        "min_pause_sec": MIN_PAUSE_SEC,
        "pauses": [[ms(a), ms(b)] for a, b in pauses],
        "protected": [[ms(a), ms(b)] for a, b in protected],
    }


def _music(slices: list[Slice], quiet: float, step: float) -> list[tuple[int, int]]:
    steady = [False] * len(slices)
    last = max(0, len(slices) - WINDOW)
    for start in [*range(0, last, WINDOW // 4), last]:
        window = slices[start : start + WINDOW]
        level = sum(s.level for s in window) / len(window)
        crossings = sum(s.crossings for s in window) / len(window)
        if level < quiet:
            continue
        dips = sum(s.level < level / 2 for s in window) / len(window)
        hisses = sum(s.crossings > crossings * 1.5 for s in window) / len(window)
        if dips <= NO_DIPS or (dips <= DIPS and hisses <= HISSES):
            steady[start : start + len(window)] = [True] * len(window)
    joined: list[tuple[int, int]] = []
    for a, b in _runs(steady):
        if joined and (a - joined[-1][1]) * step <= JOIN_SEC:
            joined[-1] = (joined[-1][0], b)
        else:
            joined.append((a, b))
    return [(a, b) for a, b in joined if (b - a) * step >= MUSIC_SEC]


def from_words(words: list[dict[str, Any]] | None, approximate: bool) -> dict[str, Any] | None:
    """Long gaps between exactly timed words. It can't tell music from silence, and says so.

    None when the times are guesses or there is no long gap, so nothing is promised. Words that
    start together have the times of their caption line, which leaves the screen while people talk."""
    if approximate or not words:
        return None
    if any(a["start"] == b["start"] for a, b in zip(words, words[1:], strict=False)):
        return None
    pauses, heard = [], words[0]["end"]
    for word in words[1:]:
        if word["start"] - heard >= LONG_PAUSE_SEC:
            pauses.append([round(heard * 1000), round(word["start"] * 1000)])
        heard = max(heard, word["end"])
    if not pauses:
        return None
    return {
        "source": "transcript",
        "music_analyzed": False,
        "min_pause_sec": LONG_PAUSE_SEC,
        "pauses": pauses,
        "protected": [],
    }
