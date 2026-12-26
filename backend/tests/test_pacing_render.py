"""Tests for Silero VAD helpers, chapter rebasing, Car M4A (-16 LUFS + chapters), and MP4 renders."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from kural_core.contracts import PacingConfig
from kural_pacing import (
    ChapterMarker,
    SpeechInterval,
    build_atempo_chain,
    build_edl_from_intervals,
    coalesce_edl_segments,
    detect_speech_intervals,
    extract_pcm_wav_16k,
    map_orig_to_paced,
    map_paced_to_orig,
    probe_media_info,
    render_car_m4a,
    render_paced_mp4,
    slice_and_rebase_edl,
)

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe required for render tests",
)


def _synth_multi_pause_wav(path: Path) -> None:
    """Create a 6-second WAV: tone (0-1.5s), silence (1.5-3.0s), tone (3.0-4.5s), silence (4.5-6.0s)."""
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.5",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=16000:cl=mono:d=1.5",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=523.25:duration=1.5",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=16000:cl=mono:d=1.5",
            "-filter_complex",
            "[0:a][1:a][2:a][3:a]concat=n=4:v=0:a=1[a]",
            "-map",
            "[a]",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(path),
        ],
        check=True,
        capture_output=True,
    )


def _synth_test_mp4(path: Path) -> None:
    """Create a 4-second MP4 with color bars and a 440Hz tone."""
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=4:size=320x180:rate=24",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=4",
            "-shortest",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(path),
        ],
        check=True,
        capture_output=True,
    )


def test_build_atempo_chain_and_coalesce() -> None:
    assert build_atempo_chain(1.0) == "anull"
    assert build_atempo_chain(1.5) == "atempo=1.5000"
    assert build_atempo_chain(3.0) == "atempo=2.0,atempo=1.5000"
    assert build_atempo_chain(0.4) == "atempo=0.5,atempo=0.8000"

    cfg = PacingConfig(base_speed=1.25, pause_floor_ms=250, silence_speed=3.0)
    edl = build_edl_from_intervals(
        [SpeechInterval(start_ms=0, end_ms=1000), SpeechInterval(start_ms=1100, end_ms=2000)],
        2000,
        cfg,
    )
    assert len(coalesce_edl_segments(edl)) >= 1


def test_slice_and_rebase_edl_for_chapter_range() -> None:
    cfg = PacingConfig(base_speed=1.25, pause_floor_ms=250, silence_speed=3.0)
    edl = build_edl_from_intervals(
        [
            SpeechInterval(start_ms=0, end_ms=2000),
            SpeechInterval(start_ms=3500, end_ms=5500),
            SpeechInterval(start_ms=6500, end_ms=8000),
        ],
        8000,
        cfg,
    )
    sliced = slice_and_rebase_edl(edl, start_ms=3500, end_ms=8000)
    assert sliced[0].orig_start_ms == 0
    assert sliced[0].paced_start_ms == 0
    assert sliced[-1].orig_end_ms == 4500
    assert sliced[-1].paced_end_ms < 4500


@pytest.mark.asyncio
async def test_render_car_m4a_with_chapters_lufs_and_time_map_drift(tmp_path: Path) -> None:
    src_wav = tmp_path / "src.wav"
    out_m4a = tmp_path / "car.m4a"
    _synth_multi_pause_wav(src_wav)

    pcm_wav = await extract_pcm_wav_16k(src_wav, tmp_path / "pcm16.wav")
    _intervals, total_ms, engine = detect_speech_intervals(pcm_wav)
    assert engine in {"pysilero_vad", "rms_fallback"}
    assert abs(total_ms - 6000) <= 100

    # Use explicit speech intervals so test is deterministic on synthetic sine waves
    cfg = PacingConfig(base_speed=1.2, pause_floor_ms=250, silence_speed=3.0)
    edl = build_edl_from_intervals(
        [SpeechInterval(start_ms=0, end_ms=1500), SpeechInterval(start_ms=3000, end_ms=4500)],
        6000,
        cfg,
    )
    result = await render_car_m4a(
        src_wav,
        out_m4a,
        edl,
        title="Test Discourse",
        chapters=[
            ChapterMarker(title="Opening", start_ms=0, end_ms=3000),
            ChapterMarker(title="Second Verse", start_ms=3000, end_ms=6000),
        ],
    )
    assert out_m4a.exists()
    assert result.byte_size > 1000
    assert result.encoder_used == "aac"
    planned_ms = result.time_map[-1][1]
    assert abs(result.duration_ms - planned_ms) <= 150
    assert result.duration_ms < 4600  # meaningfully compressed from 6000 ms
    if result.lufs_integrated is not None:
        assert -20.0 <= result.lufs_integrated <= -12.0

    # Verify inverse map round-trip stays within <= 50 ms
    roundtrip = map_paced_to_orig(result.time_map, map_orig_to_paced(result.time_map, 3200))
    assert abs(roundtrip - 3200) <= 50

    # Verify chapter metadata was embedded by ffprobe
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_chapters",
            "-print_format",
            "json",
            str(out_m4a),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert "Opening" in proc.stdout
    assert "Second Verse" in proc.stdout


@pytest.mark.asyncio
async def test_render_paced_mp4_with_auto_encoder(tmp_path: Path) -> None:
    src_mp4 = tmp_path / "src.mp4"
    out_mp4 = tmp_path / "paced.mp4"
    _synth_test_mp4(src_mp4)

    cfg = PacingConfig(base_speed=1.25, pause_floor_ms=250, silence_speed=3.0)
    edl = build_edl_from_intervals(
        [SpeechInterval(start_ms=0, end_ms=1500), SpeechInterval(start_ms=2500, end_ms=4000)],
        4000,
        cfg,
    )
    res = await render_paced_mp4(src_mp4, out_mp4, edl, title="Paced Test")
    assert out_mp4.exists()
    assert res.byte_size > 2000
    assert res.encoder_used in {"h264_videotoolbox", "libx264"}
    probe = await probe_media_info(out_mp4)
    assert probe.has_video and probe.has_audio
    assert probe.duration_ms < 3600


@pytest.mark.asyncio
async def test_chapter_export_reads_source_offset_not_time_zero(tmp_path: Path) -> None:
    # First 3s are complete silence; 3s-6s contain an audible 440Hz tone.
    src_wav = tmp_path / "silence_then_tone.wav"
    out_m4a = tmp_path / "chapter_3_to_6.m4a"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=16000:cl=mono:d=3",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=3",
            "-filter_complex",
            "[0:a][1:a]concat=n=2:v=0:a=1[a]",
            "-map",
            "[a]",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(src_wav),
        ],
        check=True,
        capture_output=True,
    )

    cfg = PacingConfig(base_speed=1.0, pause_floor_ms=250, silence_speed=2.0)
    full_edl = build_edl_from_intervals([SpeechInterval(start_ms=3000, end_ms=6000)], 6000, cfg)
    chapter_edl = slice_and_rebase_edl(full_edl, 3000, 6000, rebase_orig=False)
    assert chapter_edl[0].orig_start_ms == 3000
    assert chapter_edl[0].paced_start_ms == 0

    res = await render_car_m4a(src_wav, out_m4a, chapter_edl, title="Chapter 2")
    assert res.time_map[0] == [3000, 0]
    # Audible tone must be present (if renderer had read [0, 3s] silence, loudness would be None / -inf).
    assert res.lufs_integrated is not None and res.lufs_integrated > -30.0
