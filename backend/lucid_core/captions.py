"""Caption files to timed words, and timed words to readable paragraphs.

A word is {"text", "start", "end"} in seconds. A VTT cue is treated as one long "word".
"""

from __future__ import annotations

import html
import json
import re
from typing import Any

Word = dict[str, Any]

LONG_PAUSE_SEC = 2.5
TARGET_CHARS = 280  # look for a sentence end after this many characters
MAX_CHARS = 520  # and break anyway here (auto captions often have no punctuation)
SENTENCE_END = (".", "?", "!", "।", "॥")

_TIME = re.compile(r"(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})")
_TAG = re.compile(r"<[^>]*>")


def _clean(text: str) -> str:
    # YouTube writes ">>" where the speaker changes.
    return " ".join(w for w in html.unescape(text).split() if w != ">>")


def parse_json3(payload: str) -> tuple[list[Word], bool]:
    """YouTube's json3 captions, and whether it timed the words or only the lines they are in. A line
    leaves the screen while people talk, so line times say nothing about pauses."""
    words: list[Word] = []
    timed = False
    for event in json.loads(payload).get("events", []):
        start_ms = event.get("tStartMs", 0)
        event_end = (start_ms + event.get("dDurationMs", 0)) / 1000
        for segment in event.get("segs", []):
            timed = timed or bool(segment.get("tOffsetMs"))
            start = (start_ms + segment.get("tOffsetMs", 0)) / 1000
            for text in _clean(segment.get("utf8", "")).split():
                words.append({"text": text, "start": start, "end": event_end})
    # Auto-caption events overlap, so a word ends where the next one starts.
    for current, following in zip(words, words[1:], strict=False):
        if following["start"] > current["start"]:
            current["end"] = min(current["end"], following["start"])
    return words, timed


def _seconds(stamp: str) -> float:
    match = _TIME.search(stamp)
    if not match:
        raise ValueError(f"Bad caption time: {stamp!r}")
    hours, minutes, seconds, millis = (int(part or 0) for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds + millis / 1000


def parse_webvtt(text: str) -> list[Word]:
    cues: list[Word] = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        lines = block.strip().split("\n")
        timing = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if timing is None:
            continue
        start, end = lines[timing].split("-->")
        spoken = _clean(_TAG.sub("", " ".join(lines[timing + 1 :])))
        if spoken:
            cues.append({"text": spoken, "start": _seconds(start), "end": _seconds(end)})
    return cues


def paragraphs(words: list[Word]) -> list[Word]:
    """Group words into paragraphs at long pauses, or at a sentence end once long enough."""
    result: list[Word] = []
    group: list[Word] = []
    size = 0

    def flush() -> None:
        nonlocal size
        if group:
            result.append(
                {
                    "text": " ".join(w["text"] for w in group),
                    "start": group[0]["start"],
                    "end": max(w["end"] for w in group),
                }
            )
            group.clear()
            size = 0

    for word in words:
        if group and word["start"] - group[-1]["end"] >= LONG_PAUSE_SEC:
            flush()
        group.append(word)
        size += len(word["text"]) + 1
        if size >= MAX_CHARS or (size >= TARGET_CHARS and word["text"].endswith(SENTENCE_END)):
            flush()
    flush()
    return result
