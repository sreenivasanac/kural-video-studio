"""The faster MP4: pictures in separately encoded pieces, joined under one unbroken sound track.

Sound encoded piece by piece would gain a few milliseconds of padding at every join and drift over a
long talk, so only the pictures are cut into pieces.
"""

from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from lucid_pacing.audio import MARGIN_SEC, write_paced
from lucid_pacing.config import CHUNK_SEC, FPS, SAMPLE_RATE
from lucid_pacing.ffmpeg import BASE, RenderError, Tick, filter_flag, probe, run
from lucid_pacing.planner import Segment

CHUNK_FRAMES = CHUNK_SEC * FPS
MAX_HEIGHT = 720
MIN_GAP_SEC = 0.012  # a 60 fps talk at 2x would otherwise need 120 pictures a second
PICTURE_SHARE = 0.85  # of the time a render takes


def _choose(parts: list[Segment], begin: float, now: str, value: Callable[[Segment], str]) -> str:
    """An ffmpeg expression with `value` of the part a frame is in, or of the part before it when the
    frame is inside a cut. `now` is the filter's name for the frame's time. Halving the list keeps
    the nesting shallow."""
    if len(parts) > 1:
        half = len(parts) // 2
        left = _choose(parts[:half], begin, now, value)
        right = _choose(parts[half:], begin, now, value)
        return f"if(lt({now},{parts[half].src_start - begin:.6f}),{left},{right})"
    return value(parts[0])


def _filter(parts: list[Segment], begin: float, from_sec: float, first: int) -> str:
    """Each frame that is kept moves to its exact moment. On a steady grid every picture would be up
    to half a frame away from its sound, on top of what stretching does to the sound. `begin` is where
    reading starts and `from_sec` where this piece does: what is read before it was shown already."""

    def kept(part: Segment) -> str:
        # The last part runs on: the encoder stops at the end of the piece.
        end = part.src_end + (MARGIN_SEC if part is parts[-1] else 0)
        start = max(part.src_start, from_sec)
        return f"between(t,{start - begin - 1e-4:.6f},{end - begin - 1e-4:.6f})"

    def moved(part: Segment) -> str:
        start = part.out_start - first / FPS
        return f"{start:.6f}+(T-{part.src_start - begin:.6f})/{part.rate:.9f}"

    return (
        f"[0:v:0]settb=1/90000,select='{_choose(parts, begin, 't', kept)}',"
        f"setpts='max(0,{_choose(parts, begin, 'T', moved)})/TB',"
        f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{MIN_GAP_SEC})',"
        f"scale=-2:'trunc(min({MAX_HEIGHT},ih)/2)*2',format=yuv420p,"
        "tpad=stop_mode=clone:stop=-1[out]"
    )


def _encode_pictures(source: Path, segments: list[Segment], scratch: Path, tick: Tick) -> Path:
    total = segments[-1].last_frame
    script, names = scratch / "pictures.txt", []
    for first in range(0, total, CHUNK_FRAMES):
        last = min(first + CHUNK_FRAMES, total)
        parts = [s for s in segments if s.first_frame < last and s.last_frame > first]
        head, tail = parts[0], parts[-1]
        from_sec = (
            head.src_start + (max(first, head.first_frame) / FPS - head.out_start) * head.rate
        )
        to_sec = tail.src_start + (min(last, tail.last_frame) / FPS - tail.out_start) * tail.rate
        begin = max(0.0, from_sec - MARGIN_SEC)
        script.write_text(_filter(parts, begin, from_sec, first))
        name = f"piece-{first // CHUNK_FRAMES:04d}.mp4"
        run(
            ["-ss", f"{begin:.6f}", "-t", f"{to_sec - begin + MARGIN_SEC:.6f}",
             "-i", f"file:{source}", filter_flag(), str(script), "-map", "[out]", "-an",
             "-t", f"{(last - first) / FPS:.6f}", "-fps_mode", "vfr", "-enc_time_base", "1:90000",
             # Without frames that lean on later ones, pieces join without reordering.
             "-c:v", "libx264", "-preset", "veryfast", "-bf", "0", "-crf", "23",
             "-pix_fmt", "yuv420p", "-video_track_timescale", "90000",
             str(scratch / name)],
            (last - first) / FPS,
            lambda share, a=first, n=last - first: tick((a + share * n) / total),
        )  # fmt: skip
        names.append((name, (last - first) / FPS))
    listing = scratch / "pieces.txt"
    listing.write_text(
        # "inpoint 0": a piece whose first picture comes a moment in must not be moved up to it.
        "".join(f"file '{name}'\ninpoint 0\nduration {length:.6f}\n" for name, length in names)
    )
    return listing


def render_mp4(
    source: Path, segments: list[Segment], scratch: Path, target: Path, tick: Tick
) -> None:
    if not segments:
        raise RenderError("Nothing is left to render")
    listing = _encode_pictures(source, segments, scratch, lambda s: tick(s * PICTURE_SHARE))
    # One encoder takes the whole sound, so there is no join in it anywhere.
    command = [
        *BASE, "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "2", "-i", "pipe:0",
        "-f", "concat", "-safe", "0", "-i", str(listing), "-map", "1:v", "-map", "0:a",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(target),
    ]  # fmt: skip
    with tempfile.TemporaryFile() as errors:
        encoder = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=errors)
        assert encoder.stdin
        try:
            try:
                write_paced(
                    source, segments, 2, scratch, encoder.stdin,
                    lambda s: tick(PICTURE_SHARE + s * (1 - PICTURE_SHARE)),
                )  # fmt: skip
                encoder.stdin.close()
            except BrokenPipeError:
                pass  # the encoder stopped; its own message says why
            while encoder.poll() is None:
                try:
                    encoder.wait(1)
                except subprocess.TimeoutExpired:
                    tick(1)
        finally:
            encoder.kill()
            encoder.wait()
        if encoder.returncode:
            errors.seek(0)
            raise RenderError(errors.read().decode(errors="replace")[-600:])
    _check(target, segments[-1].out_end)


def _check(path: Path, length: float) -> None:
    streams = {s["codec_type"]: s for s in probe(path)["streams"]}
    for kind in ("video", "audio"):
        if kind not in streams or abs(float(streams[kind]["duration"]) - length) > 0.05:
            raise RenderError(f"The finished file's {kind} isn't {length:.2f} s long")
