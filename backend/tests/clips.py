"""Test talks with a flash and a burst of tone at known moments, and finding them in a finished file
by decoding it. Nothing here asks the renderer where it put anything."""

import subprocess
from array import array
from pathlib import Path

RATE = 48_000
BURST_SEC = 0.12


def ffmpeg(*args: str) -> bytes:
    command = ["ffmpeg", "-v", "error", "-nostdin", "-y", *args]
    done = subprocess.run(command, capture_output=True, timeout=600)
    assert done.returncode == 0, done.stderr.decode()[-800:]
    return done.stdout


def make_talk(
    path: Path,
    seconds: float,
    marks: list[float],
    speech: Path | None = None,
    size: str = "320x180",
    level: float = 0.05,
) -> Path:
    """Low babble (or real speech, looped) with a white flash and a loud burst at each mark."""
    at = "+".join(f"between(t,{m},{m + BURST_SEC})" for m in marks) or "0"
    burst = f"aevalsrc='0.7*sin(2*PI*1000*t)*({at})':s={RATE}:d={seconds}"
    under = (
        ["-stream_loop", "-1", "-i", str(speech)]
        if speech
        else ["-f", "lavfi", "-i", f"anoisesrc=a={level}:c=pink:r={RATE}:d={seconds}:seed=7"]
    )
    flash = f"color=c=0x102030:s={size}:r=30:d={seconds},drawbox=c=white:t=fill:enable='{at}'"
    ffmpeg(
        "-f", "lavfi", "-i", flash, "-f", "lavfi", "-i", burst, *under, "-filter_complex",
        f"[2:a]aresample={RATE},volume={0.3 if speech else 1}[u];[1:a][u]amix=2:normalize=0[a]",
        "-map", "0:v", "-map", "[a]", "-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast",
        "-g", "150", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", str(path),
    )  # fmt: skip
    return path


def heard_at(path: Path, near: float, reach: float = 1.0) -> float:
    """The second the burst nearest `near` starts, from the decoded sound."""
    begin = max(0.0, near - reach)
    raw = ffmpeg(
        "-ss", f"{begin:.6f}", "-t", str(reach * 2), "-i", str(path), "-vn", "-ac", "1",
        "-ar", str(RATE), "-f", "s16le", "-",
    )  # fmt: skip
    samples = array("h", raw)
    loud = max(map(abs, samples)) / 2
    return begin + next(i for i, x in enumerate(samples) if abs(x) > loud) / RATE


def seen_at(path: Path, near: float, reach: float = 1.0) -> float:
    """The second the flash nearest `near` starts, from the decoded pictures."""
    begin = max(0.0, near - reach)
    raw = subprocess.run(
        ["ffmpeg", "-v", "info", "-nostdin", "-copyts", "-ss", f"{begin:.6f}",
         "-t", str(reach * 2), "-i", str(path), "-an", "-vf",
         "signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "-"],
        capture_output=True, text=True, timeout=600,
    ).stdout.splitlines()  # fmt: skip
    for stamp, value in zip(raw[::2], raw[1::2], strict=True):
        if float(value.split("=")[1]) > 130:
            return float(stamp.split("pts_time:")[1])
    raise AssertionError(f"No flash near {near}")
