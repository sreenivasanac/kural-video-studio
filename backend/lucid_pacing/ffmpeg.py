"""How this machine's ffmpeg takes a long filter, and reading facts about files."""

from __future__ import annotations

import json
import subprocess
import tempfile
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import IO, Any

from lucid_pacing.process import run_watched

Tick = Callable[[float], None]
"""Told how far a step is, 0 to 1. May raise to stop it."""

BASE = ["ffmpeg", "-v", "error", "-nostdin", "-y"]


class RenderError(Exception):
    """ffmpeg failed, or the finished file isn't what was asked for."""


@lru_cache
def filter_flag() -> str:
    """The option that reads a filter from a file. ffmpeg 7 renamed it and 9 dropped the old name,
    so ask the program itself instead of trusting its version number."""
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / "probe.txt"
        script.write_text("anullsrc=d=0.05[out]")
        for flag in ("-/filter_complex", "-filter_complex_script"):
            command = [*BASE, flag, str(script), "-map", "[out]", "-f", "null", "-"]
            if subprocess.run(command, capture_output=True, timeout=20).returncode == 0:
                return flag
    raise RenderError("This ffmpeg can't read a filter from a file.")


def seconds_done(output: str) -> float:
    """The last position in what `-progress` printed."""
    stamps = [line[12:] for line in output.splitlines() if line.startswith("out_time_us=")]
    return int(stamps[-1]) / 1e6 if stamps and stamps[-1].lstrip("-").isdigit() else 0.0


def run(args: list[str], length: float, tick: Tick) -> str:
    """Run ffmpeg to a file of `length` seconds. Returns what it wrote to stderr."""
    command = [*BASE, "-progress", "pipe:1", "-stats_period", "0.5", *args]
    done = run_watched(command, lambda out: tick(min(1, seconds_done(out) / max(length, 0.1))))
    if done.returncode:
        raise RenderError(done.stderr[-600:])
    return done.stderr


def stream(args: list[str], sink: IO[bytes], tick: Callable[[int], None]) -> None:
    """Run ffmpeg and pass what it makes on to `sink`. `tick` hears how many bytes that is so far."""
    sent = 0
    with tempfile.TemporaryFile() as errors:
        process = subprocess.Popen([*BASE, *args, "pipe:1"], stdout=subprocess.PIPE, stderr=errors)
        assert process.stdout
        try:
            while data := process.stdout.read(256 * 1024):
                sink.write(data)
                sent += len(data)
                tick(sent)
            process.wait()
        finally:
            process.kill()
            process.wait()
            process.stdout.close()
        if process.returncode:
            errors.seek(0)
            raise RenderError(errors.read().decode(errors="replace")[-600:])


def probe(path: Path) -> dict[str, Any]:
    done = subprocess.run(
        ["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_format", "-show_streams",
         "-show_chapters", "-of", "json", "-i", f"file:{path}"],
        capture_output=True, text=True, timeout=60,
    )  # fmt: skip
    if done.returncode:
        raise RenderError(done.stderr[-600:])
    return json.loads(done.stdout)
