"""The faster MP4: pictures in separately encoded pieces, joined under one unbroken sound track.

Sound encoded piece by piece would gain a few milliseconds of padding at every join and drift over a
long talk, so only the pictures are cut into pieces.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from lucid_pacing.audio import MARGIN_SEC, write_paced
from lucid_pacing.config import CHUNK_SEC, FPS, SAMPLE_RATE
from lucid_pacing.ffmpeg import BASE, RenderError, Tick, filter_flag, probe, run
from lucid_pacing.planner import Segment

CHUNK_FRAMES = CHUNK_SEC * FPS
MAX_HEIGHT = 720
PICTURE_SHARE = 0.85  # of the time a render takes


def _output_time(parts: list[Segment], begin: float, zero: float) -> str:
    """An ffmpeg expression from a frame's time in the source to its time in the piece.
    A frame inside a cut goes to the cut itself. Halving the list keeps the nesting shallow."""
    if len(parts) > 1:
        half = len(parts) // 2
        left = _output_time(parts[:half], begin, zero)
        right = _output_time(parts[half:], begin, zero)
        return f"if(lt(T,{parts[half].src_start - begin:.6f}),{left},{right})"
    part = parts[0]
    inside = f"min(T,{part.src_end - begin:.6f})-{part.src_start - begin:.6f}"
    return f"{part.out_start - zero:.6f}+({inside})/{part.rate:.9f}"


def _filter(parts: list[Segment], begin: float, first: int) -> str:
    return (
        f"[0:v:0]settb=1/90000,setpts='({_output_time(parts, begin, first / FPS)})/TB',"
        f"fps={FPS}:start_time=0:round=near,"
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
        script.write_text(_filter(parts, begin, first))
        name = f"piece-{first // CHUNK_FRAMES:04d}.mp4"
        run(
            ["-ss", f"{begin:.6f}", "-t", f"{to_sec - begin + MARGIN_SEC:.6f}",
             "-i", f"file:{source}", filter_flag(), str(script), "-map", "[out]", "-an",
             "-frames:v", str(last - first), "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "23", "-pix_fmt", "yuv420p", "-video_track_timescale", "90000",
             str(scratch / name)],
            (last - first) / FPS,
            lambda share, a=first, n=last - first: tick((a + share * n) / total),
        )  # fmt: skip
        names.append(name)
    listing = scratch / "pieces.txt"
    listing.write_text("".join(f"file '{name}'\n" for name in names))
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
