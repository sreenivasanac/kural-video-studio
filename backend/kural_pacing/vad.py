"""Silero VAD (zero-torch ONNX via ``pysilero-vad``) and FFprobe media utilities."""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import shutil
import wave
from array import array
from pathlib import Path

from pydantic import BaseModel

from kural_pacing.planner import SpeechInterval


class MediaProbeInfo(BaseModel):
    """Basic media stream metadata returned by ``ffprobe``."""

    duration_ms: int = 0
    has_audio: bool = False
    has_video: bool = False
    sample_rate: int | None = None
    channels: int | None = None
    audio_codec: str | None = None
    video_codec: str | None = None


async def probe_media_info(media_path: Path | str) -> MediaProbeInfo:
    """Inspect duration and stream codecs via ``ffprobe`` (shell-free)."""
    path = Path(media_path)
    if not path.exists():
        raise FileNotFoundError(f"Media file not found: {path}")
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("ffprobe is not installed or not on PATH.")

    proc = await asyncio.create_subprocess_exec(
        ffprobe,
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=30.0)
    except (TimeoutError, asyncio.CancelledError) as exc:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await proc.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise RuntimeError(f"ffprobe timed out on {path.name}") from exc

    if proc.returncode != 0:
        raise RuntimeError(
            f"ffprobe failed ({proc.returncode}): {stderr_b.decode('utf-8', errors='replace').strip()}"
        )

    payload = json.loads(stdout_b.decode("utf-8", errors="replace"))
    fmt = payload.get("format") or {}
    streams = payload.get("streams") or []

    duration_ms = 0
    raw_dur = fmt.get("duration")
    if raw_dur is not None:
        try:
            duration_ms = max(0, int(round(float(raw_dur) * 1000)))
        except ValueError:
            duration_ms = 0

    has_audio = False
    has_video = False
    sample_rate: int | None = None
    channels: int | None = None
    audio_codec: str | None = None
    video_codec: str | None = None

    for st in streams:
        codec_type = st.get("codec_type")
        if codec_type == "audio" and not has_audio:
            has_audio = True
            audio_codec = st.get("codec_name")
            sr = st.get("sample_rate")
            sample_rate = int(sr) if sr is not None else None
            ch = st.get("channels")
            channels = int(ch) if ch is not None else None
        elif codec_type == "video" and not has_video:
            has_video = True
            video_codec = st.get("codec_name")

    return MediaProbeInfo(
        duration_ms=duration_ms,
        has_audio=has_audio,
        has_video=has_video,
        sample_rate=sample_rate,
        channels=channels,
        audio_codec=audio_codec,
        video_codec=video_codec,
    )


async def extract_pcm_wav_16k(
    input_path: Path | str,
    out_wav_path: Path | str,
    *,
    timeout_sec: float = 180.0,
) -> Path:
    """Decode any input audio/video to 16 kHz mono 16-bit PCM WAV for Silero VAD."""
    src = Path(input_path)
    dst = Path(out_wav_path)
    if not src.exists():
        raise FileNotFoundError(f"Input media not found: {src}")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not installed or not on PATH.")

    dst.parent.mkdir(parents=True, exist_ok=True)
    proc = await asyncio.create_subprocess_exec(
        ffmpeg,
        "-y",
        "-i",
        str(src),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(dst),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
    except (TimeoutError, asyncio.CancelledError) as exc:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await proc.wait()
        with contextlib.suppress(OSError):
            dst.unlink(missing_ok=True)
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise RuntimeError(f"ffmpeg PCM extraction timed out after {timeout_sec}s") from exc

    if proc.returncode != 0:
        raise RuntimeError(
            f"ffmpeg PCM extraction failed ({proc.returncode}): "
            f"{stderr_b.decode('utf-8', errors='replace').strip()}"
        )
    return dst


def _detect_rms_chunk_probs(pcm_bytes: bytes, chunk_bytes: int) -> list[float]:
    probs: list[float] = []
    for offset in range(0, len(pcm_bytes) - chunk_bytes + 1, chunk_bytes):
        samples = array("h", pcm_bytes[offset : offset + chunk_bytes])
        if not samples:
            probs.append(0.0)
            continue
        rms = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768.0
        probs.append(min(1.0, rms / 0.04))
    return probs


def _probs_to_intervals(
    probs: list[float],
    *,
    chunk_ms: float,
    total_ms: int,
    threshold: float,
    min_speech_ms: int,
    min_silence_ms: int,
) -> list[SpeechInterval]:
    raw_intervals: list[tuple[int, int]] = []
    in_speech = False
    start_ms = 0
    neg_threshold = max(0.15, threshold - 0.15)
    silence_accum_ms = 0.0
    silence_start_ms = 0

    for idx, prob in enumerate(probs):
        cur_ms = int(round(idx * chunk_ms))
        if not in_speech:
            if prob >= threshold:
                in_speech = True
                start_ms = cur_ms
                silence_accum_ms = 0.0
        elif prob < neg_threshold:
            if silence_accum_ms == 0.0:
                silence_start_ms = cur_ms
            silence_accum_ms += chunk_ms
            if silence_accum_ms >= min_silence_ms:
                raw_intervals.append((start_ms, min(total_ms, silence_start_ms)))
                in_speech = False
                silence_accum_ms = 0.0
        else:
            silence_accum_ms = 0.0

    if in_speech:
        raw_intervals.append((start_ms, total_ms))

    filtered: list[SpeechInterval] = []
    for s_ms, e_ms in raw_intervals:
        if e_ms - s_ms >= min_speech_ms:
            filtered.append(SpeechInterval(start_ms=max(0, s_ms), end_ms=min(total_ms, e_ms)))
    return filtered


def detect_speech_intervals(
    wav_path: Path | str,
    *,
    threshold: float = 0.45,
    min_speech_ms: int = 120,
    min_silence_ms: int = 180,
    use_rms_fallback: bool = True,
) -> tuple[list[SpeechInterval], int, str]:
    """Run ``pysilero-vad`` on a 16 kHz mono 16-bit PCM WAV.

    Returns ``(intervals, total_duration_ms, engine_used)``.
    Falls back to RMS energy VAD only if ``pysilero-vad`` cannot initialize.
    """
    path = Path(wav_path)
    if not path.exists():
        raise FileNotFoundError(f"WAV file not found: {path}")

    with wave.open(str(path), "rb") as wf:
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2 or wf.getframerate() != 16000:
            raise ValueError(
                f"Expected 16kHz mono 16-bit PCM WAV, got "
                f"{wf.getframerate()}Hz {wf.getnchannels()}ch {wf.getsampwidth() * 8}bit."
            )
        pcm_bytes = wf.readframes(wf.getnframes())
        total_ms = int(round((wf.getnframes() / 16000.0) * 1000.0))

    chunk_samples = 512
    chunk_bytes = chunk_samples * 2
    chunk_ms = (chunk_samples / 16000.0) * 1000.0  # 32.0 ms

    engine_used = "pysilero_vad"
    probs: list[float] = []
    try:
        from pysilero_vad import SileroVoiceActivityDetector

        vad = SileroVoiceActivityDetector()
        vad.reset()
        chunk_bytes = vad.chunk_bytes()
        chunk_ms = (vad.chunk_samples() / 16000.0) * 1000.0
        for offset in range(0, len(pcm_bytes) - chunk_bytes + 1, chunk_bytes):
            probs.append(float(vad.process_chunk(pcm_bytes[offset : offset + chunk_bytes])))
    except Exception:
        if not use_rms_fallback:
            raise
        engine_used = "rms_fallback"
        probs = _detect_rms_chunk_probs(pcm_bytes, chunk_bytes)

    intervals = _probs_to_intervals(
        probs,
        chunk_ms=chunk_ms,
        total_ms=total_ms,
        threshold=threshold,
        min_speech_ms=min_speech_ms,
        min_silence_ms=min_silence_ms,
    )
    return intervals, total_ms, engine_used
