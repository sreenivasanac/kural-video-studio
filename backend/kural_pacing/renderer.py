"""FFmpeg / VideoToolbox renderer for breath-safe Car M4A and paced MP4 artifacts.

Guarantees:
- Uses ``-filter_complex_script`` temp file to avoid OS ``ARG_MAX`` on long discourses.
- Never applies fades/crossfades to segments <= 30 ms.
- Uses click-free edge fades (8 ms) + ``concat`` rather than overlapping ``acrossfade``
  so cumulative ``orig_ms <-> paced_ms`` sync drift stays <= 50 ms even over 1+ hour talks.
- Auto-detects ``h264_videotoolbox`` on Apple Silicon and falls back to ``libx264``.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from pydantic import BaseModel, Field

from kural_pacing.planner import EDLSegment, compute_time_map, map_orig_to_paced
from kural_pacing.vad import probe_media_info

_MIN_FADE_SEG_MS = 30
_FADE_SEC = 0.008


class ChapterMarker(BaseModel):
    """Chapter marker expressed in original timeline milliseconds."""

    title: str
    start_ms: int = Field(..., ge=0)
    end_ms: int | None = None


class RenderResult(BaseModel):
    """Metadata returned after rendering a Car M4A or paced MP4 artifact."""

    output_path: str
    duration_ms: int
    byte_size: int
    time_map: list[list[int]]
    encoder_used: str
    lufs_integrated: float | None = None
    segments_rendered: int = 0


def build_atempo_chain(speed: float) -> str:
    """Build an FFmpeg ``atempo`` chain covering any positive speed factor (each stage in [0.5, 2.0])."""
    target = max(0.25, min(8.0, float(speed)))
    if abs(target - 1.0) < 0.005:
        return "anull"
    stages: list[str] = []
    remaining = target
    while remaining > 2.0:
        stages.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5:
        stages.append("atempo=0.5")
        remaining /= 0.5
    if abs(remaining - 1.0) >= 0.005:
        stages.append(f"atempo={remaining:.4f}")
    return ",".join(stages) if stages else "anull"


def slice_and_rebase_edl(
    edl: list[EDLSegment],
    start_ms: int | None = None,
    end_ms: int | None = None,
    *,
    rebase_orig: bool = True,
) -> list[EDLSegment]:
    """Slice an EDL to ``[start_ms, end_ms]``.

    Always rebases ``paced_*`` timestamps from 0. When ``rebase_orig=False``,
    keeps ``orig_start_ms``/``orig_end_ms`` in absolute source coordinates so FFmpeg
    ``atrim``/``trim``, chapter markers, and ``time_map`` share one coordinate frame.
    """
    if not edl:
        return []
    lo = max(0, start_ms) if start_ms is not None else edl[0].orig_start_ms
    hi = end_ms if end_ms is not None else edl[-1].orig_end_ms
    if hi <= lo:
        return []

    sliced: list[EDLSegment] = []
    paced_cursor = 0.0
    orig_offset = lo if rebase_orig else 0
    for seg in edl:
        if seg.orig_end_ms <= lo or seg.orig_start_ms >= hi:
            continue
        os_ = max(lo, seg.orig_start_ms)
        oe_ = min(hi, seg.orig_end_ms)
        orig_dur = oe_ - os_
        if orig_dur <= 0:
            continue
        p0 = int(round(paced_cursor))
        paced_cursor += orig_dur / max(0.1, seg.speed)
        p1 = max(p0 + 1, int(round(paced_cursor)))
        sliced.append(
            EDLSegment(
                orig_start_ms=os_ - orig_offset,
                orig_end_ms=oe_ - orig_offset,
                paced_start_ms=p0,
                paced_end_ms=p1,
                kind=seg.kind,
                speed=seg.speed,
            )
        )
    return sliced


def coalesce_edl_segments(edl: list[EDLSegment]) -> list[EDLSegment]:
    """Merge contiguous EDL segments that share the same kind and speed (within 0.01x)."""
    if not edl:
        return []
    merged: list[EDLSegment] = [edl[0].model_copy()]
    for seg in edl[1:]:
        prev = merged[-1]
        contiguous = abs(seg.orig_start_ms - prev.orig_end_ms) <= 1
        same_speed = abs(seg.speed - prev.speed) <= 0.01
        if contiguous and same_speed and seg.kind == prev.kind:
            prev.orig_end_ms = seg.orig_end_ms
            prev.paced_end_ms = seg.paced_end_ms
        else:
            merged.append(seg.model_copy())
    return merged


@functools.lru_cache(maxsize=1)
def detect_videotoolbox() -> bool:
    """Return True if the installed ``ffmpeg`` binary exposes ``h264_videotoolbox``."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    try:
        res = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return res.returncode == 0 and "h264_videotoolbox" in res.stdout
    except Exception:
        return False


def _escape_ffmetadata(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("=", "\\=")
        .replace(";", "\\;")
        .replace("#", "\\#")
        .replace("\n", " ")
        .strip()
    )


def _write_ffmetadata(
    meta_path: Path,
    chapters: list[ChapterMarker],
    time_map: list[list[int]],
    total_paced_ms: int,
    *,
    title: str | None = None,
) -> Path:
    lines = [";FFMETADATA1"]
    if title:
        lines.append(f"title={_escape_ffmetadata(title)}")
    sorted_ch = sorted(chapters, key=lambda c: c.start_ms)
    for idx, ch in enumerate(sorted_ch):
        p_start = map_orig_to_paced(time_map, ch.start_ms)
        if ch.end_ms is not None:
            p_end = map_orig_to_paced(time_map, ch.end_ms)
        elif idx + 1 < len(sorted_ch):
            p_end = map_orig_to_paced(time_map, sorted_ch[idx + 1].start_ms)
        else:
            p_end = total_paced_ms
        p_end = max(p_start + 100, min(total_paced_ms, p_end))
        lines.extend(
            [
                "",
                "[CHAPTER]",
                "TIMEBASE=1/1000",
                f"START={p_start}",
                f"END={p_end}",
                f"title={_escape_ffmetadata(ch.title)}",
            ]
        )
    meta_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return meta_path


async def _run_ffmpeg(args: list[str], *, timeout_sec: float = 600.0) -> tuple[str, str]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not installed or not on PATH.")
    proc = await asyncio.create_subprocess_exec(
        ffmpeg,
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
    except (TimeoutError, asyncio.CancelledError) as exc:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await proc.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise RuntimeError(f"ffmpeg timed out after {timeout_sec}s") from exc

    stdout_s = stdout_b.decode("utf-8", errors="replace")
    stderr_s = stderr_b.decode("utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {stderr_s[-1200:]}")
    return stdout_s, stderr_s


async def measure_integrated_lufs(media_path: Path | str) -> float | None:
    """Measure integrated loudness (LUFS) via FFmpeg ``loudnorm`` JSON output."""
    try:
        _, stderr_s = await _run_ffmpeg(
            [
                "-hide_banner",
                "-i",
                str(media_path),
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json",
                "-f",
                "null",
                "-",
            ],
            timeout_sec=120.0,
        )
    except Exception:
        return None
    matches = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr_s, flags=re.DOTALL)
    if not matches:
        return None
    try:
        data = json.loads(matches[-1])
        val = float(data["input_i"])
        return round(val, 2) if val > -99.0 else None
    except Exception:
        return None


def _build_audio_filter_script(
    segments: list[EDLSegment],
    *,
    target_lufs: float,
    crossfade_ms: int,
) -> str:
    fade_s = min(_FADE_SEC, max(0.0, crossfade_ms / 2000.0))
    lines: list[str] = []
    labels: list[str] = []
    for idx, seg in enumerate(segments):
        s_sec = seg.orig_start_ms / 1000.0
        e_sec = seg.orig_end_ms / 1000.0
        paced_dur_ms = (seg.orig_end_ms - seg.orig_start_ms) / max(0.1, seg.speed)
        chain = [f"atrim=start={s_sec:.4f}:end={e_sec:.4f}", "asetpts=PTS-STARTPTS"]
        tempo = build_atempo_chain(seg.speed)
        if tempo != "anull":
            chain.append(tempo)
        # Guard micro-segments so afade never gets negative start time
        if fade_s > 0 and paced_dur_ms > _MIN_FADE_SEG_MS:
            fade_out_st = max(0.0, (paced_dur_ms / 1000.0) - fade_s)
            chain.append(f"afade=t=in:st=0:d={fade_s:.4f}")
            chain.append(f"afade=t=out:st={fade_out_st:.4f}:d={fade_s:.4f}")
        lines.append(f"[0:a]{','.join(chain)}[a{idx}]")
        labels.append(f"[a{idx}]")

    if len(labels) == 1:
        concat_in = labels[0]
        lines.append(f"{concat_in}loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11[aout]")
    else:
        lines.append(
            f"{''.join(labels)}concat=n={len(labels)}:v=0:a=1,"
            f"loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11[aout]"
        )
    return ";\n".join(lines) + "\n"


def _build_av_filter_script(segments: list[EDLSegment], *, crossfade_ms: int) -> str:
    fade_s = min(_FADE_SEC, max(0.0, crossfade_ms / 2000.0))
    lines: list[str] = []
    pairs: list[str] = []
    for idx, seg in enumerate(segments):
        s_sec = seg.orig_start_ms / 1000.0
        e_sec = seg.orig_end_ms / 1000.0
        paced_dur_ms = (seg.orig_end_ms - seg.orig_start_ms) / max(0.1, seg.speed)

        v_chain = [
            f"trim=start={s_sec:.4f}:end={e_sec:.4f}",
            f"setpts=(PTS-STARTPTS)/{seg.speed:.4f}",
        ]
        a_chain = [
            f"atrim=start={s_sec:.4f}:end={e_sec:.4f}",
            "asetpts=PTS-STARTPTS",
        ]
        tempo = build_atempo_chain(seg.speed)
        if tempo != "anull":
            a_chain.append(tempo)
        if fade_s > 0 and paced_dur_ms > _MIN_FADE_SEG_MS:
            fade_out_st = max(0.0, (paced_dur_ms / 1000.0) - fade_s)
            a_chain.append(f"afade=t=in:st=0:d={fade_s:.4f}")
            a_chain.append(f"afade=t=out:st={fade_out_st:.4f}:d={fade_s:.4f}")

        lines.append(f"[0:v]{','.join(v_chain)}[v{idx}]")
        lines.append(f"[0:a]{','.join(a_chain)}[a{idx}]")
        pairs.append(f"[v{idx}][a{idx}]")

    if len(pairs) == 1:
        lines.append("[v0]format=yuv420p[vout]")
        lines.append("[a0]anull[aout]")
    else:
        lines.append(f"{''.join(pairs)}concat=n={len(pairs)}:v=1:a=1[vraw][aout]")
        lines.append("[vraw]format=yuv420p[vout]")
    return ";\n".join(lines) + "\n"


@functools.lru_cache(maxsize=1)
def _filter_complex_file_flag() -> str:
    """Return ``-filter_complex_script`` on FFmpeg <=6.x or ``-/filter_complex`` on FFmpeg 7+."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return "-/filter_complex"
    try:
        res = subprocess.run(
            [ffmpeg, "-hide_banner", "-h", "full"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        output = res.stdout + res.stderr
        if "-filter_complex_script" in output:
            return "-filter_complex_script"
    except Exception:
        pass
    return "-/filter_complex"


def _calibrate_time_map(time_map: list[list[int]], actual_ms: int) -> list[list[int]]:
    """Rescale paced anchors proportionally when FFmpeg segment framing causes >20ms cumulative drift."""
    if not time_map or actual_ms <= 0:
        return time_map
    planned_ms = time_map[-1][1]
    if planned_ms <= 0 or abs(actual_ms - planned_ms) <= 20:
        return time_map
    scale = actual_ms / planned_ms
    calibrated: list[list[int]] = [[time_map[0][0], time_map[0][1]]]
    for orig_ms, paced_ms in time_map[1:]:
        prev_o, prev_p = calibrated[-1]
        scaled_p = int(round(paced_ms * scale))
        if orig_ms > prev_o:
            scaled_p = max(prev_p + 1, scaled_p)
            calibrated.append([orig_ms, scaled_p])
    calibrated[-1][1] = (
        max(calibrated[-2][1] + 1, actual_ms) if len(calibrated) > 1 else max(1, actual_ms)
    )
    return calibrated


async def render_car_m4a(
    input_path: Path | str,
    output_path: Path | str,
    edl: list[EDLSegment],
    *,
    chapters: list[ChapterMarker] | None = None,
    title: str | None = None,
    target_lufs: float = -16.0,
    bitrate: str = "64k",
    crossfade_ms: int = 15,
    timeout_sec: float = 600.0,
) -> RenderResult:
    """Render a breath-safe, ``-16 LUFS`` normalized AAC-LC ``.m4a`` with optional chapters."""
    src = Path(input_path)
    dst = Path(output_path)
    if not src.exists():
        raise FileNotFoundError(f"Input media not found: {src}")
    coalesced = coalesce_edl_segments(edl)
    if not coalesced:
        raise ValueError("Cannot render empty EDL.")

    time_map = compute_time_map(coalesced)
    total_paced_ms = time_map[-1][1]
    dst.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="kural_car_") as tmpdir:
        tmp = Path(tmpdir)
        script_path = tmp / "filter.txt"
        script_path.write_text(
            _build_audio_filter_script(
                coalesced, target_lufs=target_lufs, crossfade_ms=crossfade_ms
            ),
            encoding="utf-8",
        )
        args = ["-y", "-hide_banner", "-i", str(src)]
        meta_idx: int | None = None
        if chapters:
            meta_path = _write_ffmetadata(
                tmp / "chapters.ffmeta",
                chapters,
                time_map,
                total_paced_ms,
                title=title,
            )
            args.extend(["-i", str(meta_path)])
            meta_idx = 1

        args.extend([_filter_complex_file_flag(), str(script_path), "-map", "[aout]"])
        if meta_idx is not None:
            args.extend(["-map_metadata", str(meta_idx), "-map_chapters", str(meta_idx)])
        elif title:
            args.extend(["-metadata", f"title={title}"])

        args.extend(
            [
                "-c:a",
                "aac",
                "-profile:a",
                "aac_low",
                "-b:a",
                bitrate,
                "-ar",
                "44100",
                "-movflags",
                "+faststart",
                str(dst),
            ]
        )
        await _run_ffmpeg(args, timeout_sec=timeout_sec)

    probe = await probe_media_info(dst)
    calibrated_map = _calibrate_time_map(time_map, probe.duration_ms)
    lufs = await measure_integrated_lufs(dst)
    return RenderResult(
        output_path=str(dst),
        duration_ms=probe.duration_ms,
        byte_size=dst.stat().st_size,
        time_map=calibrated_map,
        encoder_used="aac",
        lufs_integrated=lufs,
        segments_rendered=len(coalesced),
    )


async def render_paced_mp4(
    input_path: Path | str,
    output_path: Path | str,
    edl: list[EDLSegment],
    *,
    chapters: list[ChapterMarker] | None = None,
    title: str | None = None,
    prefer_videotoolbox: bool = True,
    crossfade_ms: int = 15,
    timeout_sec: float = 900.0,
) -> RenderResult:
    """Render a breath-safe paced MP4 using ``h264_videotoolbox`` when available else ``libx264``."""
    src = Path(input_path)
    dst = Path(output_path)
    if not src.exists():
        raise FileNotFoundError(f"Input media not found: {src}")
    coalesced = coalesce_edl_segments(edl)
    if not coalesced:
        raise ValueError("Cannot render empty EDL.")

    time_map = compute_time_map(coalesced)
    total_paced_ms = time_map[-1][1]
    use_vt = prefer_videotoolbox and detect_videotoolbox()
    encoder = "h264_videotoolbox" if use_vt else "libx264"
    dst.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="kural_mp4_") as tmpdir:
        tmp = Path(tmpdir)
        script_path = tmp / "filter.txt"
        script_path.write_text(
            _build_av_filter_script(coalesced, crossfade_ms=crossfade_ms),
            encoding="utf-8",
        )
        args = ["-y", "-hide_banner", "-i", str(src)]
        meta_idx: int | None = None
        if chapters:
            meta_path = _write_ffmetadata(
                tmp / "chapters.ffmeta",
                chapters,
                time_map,
                total_paced_ms,
                title=title,
            )
            args.extend(["-i", str(meta_path)])
            meta_idx = 1

        args.extend(
            [_filter_complex_file_flag(), str(script_path), "-map", "[vout]", "-map", "[aout]"]
        )
        if meta_idx is not None:
            args.extend(["-map_metadata", str(meta_idx), "-map_chapters", str(meta_idx)])
        elif title:
            args.extend(["-metadata", f"title={title}"])

        if use_vt:
            args.extend(["-c:v", "h264_videotoolbox", "-b:v", "2200k"])
        else:
            args.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "22"])

        args.extend(
            [
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-ar",
                "44100",
                "-movflags",
                "+faststart",
                str(dst),
            ]
        )
        await _run_ffmpeg(args, timeout_sec=timeout_sec)

    probe = await probe_media_info(dst)
    calibrated_map = _calibrate_time_map(time_map, probe.duration_ms)
    return RenderResult(
        output_path=str(dst),
        duration_ms=probe.duration_ms,
        byte_size=dst.stat().st_size,
        time_map=calibrated_map,
        encoder_used=encoder,
        lufs_integrated=None,
        segments_rendered=len(coalesced),
    )
