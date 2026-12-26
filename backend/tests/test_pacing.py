"""Tests for breath-safe EDL planner, monotonic time-map, adaptive curve, and 3-layer config merge."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from kural_core.contracts import (
    CarExportConfig,
    PacingConfig,
    TranscriptSegmentContract,
    resolve_effective_config,
)
from kural_pacing.planner import (
    MIN_BREATH_FLOOR_MS,
    SpeechInterval,
    build_edl_from_intervals,
    compute_adaptive_curve,
    compute_time_map,
    count_syllables,
    estimate_pacing_savings,
    map_orig_to_paced,
    map_paced_to_orig,
)


def test_edl_preserves_breath_floor_and_monotonic_time_map() -> None:
    cfg = PacingConfig(
        base_speed=1.30,
        pause_floor_ms=220,
        silence_speed=3.0,
        adaptive_curve_enabled=False,
    )
    # Three speech islands separated by long 2000ms and 3500ms silences
    intervals = [
        SpeechInterval(start_ms=0, end_ms=5000),
        SpeechInterval(start_ms=7000, end_ms=12000),
        SpeechInterval(start_ms=15500, end_ms=20000),
    ]
    edl = build_edl_from_intervals(intervals, duration_ms=20000, config=cfg)

    # Check every pause gap between speech segments preserves >= 150ms (in fact >= 220ms) breath
    speech_indices = [i for i, seg in enumerate(edl) if seg.kind == "speech"]
    assert len(speech_indices) == 3
    for idx_a, idx_b in zip(speech_indices, speech_indices[1:], strict=False):
        between = edl[idx_a + 1 : idx_b]
        breath_paced_ms = sum(s.paced_end_ms - s.paced_start_ms for s in between if s.kind == "breath")
        assert breath_paced_ms >= MIN_BREATH_FLOOR_MS
        assert breath_paced_ms >= cfg.pause_floor_ms - 2  # rounding tolerance

    # Verify strict monotonicity and roundtrip accuracy of orig_ms <-> paced_ms
    time_map = compute_time_map(edl)
    for (o0, p0), (o1, p1) in zip(time_map, time_map[1:], strict=False):
        assert o1 > o0
        assert p1 > p0

    for probe_ms in range(0, 20001, 500):
        paced = map_orig_to_paced(time_map, probe_ms)
        recovered = map_paced_to_orig(time_map, paced)
        assert abs(recovered - probe_ms) <= 5


def test_adaptive_curve_smooths_and_clamps_indic_and_english_speech() -> None:
    assert count_syllables("Advaita Vedanta") >= 5
    assert count_syllables("திருப்பாவை ஆண்டாள்") >= 4
    assert count_syllables("अद्वैत वेदान्त") >= 4

    segments = [
        TranscriptSegmentContract(
            seq=0,
            start_ms=0,
            end_ms=4000,
            text_codemix="Slow contemplative pause in Advaita.",
        ),
        TranscriptSegmentContract(
            seq=1,
            start_ms=6000,
            end_ms=10000,
            text_codemix=(
                "Rapid Sanskrit and Tamil recitation Thiruppavai Nalayira Divya Prabandham "
                "Satchidananda Paramarthika Vyavaharika Pratibhasika Vivekachudamani."
            ),
        ),
    ]
    cfg = PacingConfig(
        adaptive_curve_enabled=True,
        adaptive_min_speed=0.95,
        adaptive_max_speed=1.65,
        target_syllables_per_sec=5.2,
    )
    curve = compute_adaptive_curve(segments, duration_ms=10000, config=cfg)
    assert len(curve) > 5
    for pt in curve:
        assert cfg.adaptive_min_speed <= pt.speed <= cfg.adaptive_max_speed

    # Verify slew rate smoothing between consecutive 0.5s frames (<= 0.08 per 0.5s frame)
    for a, b in zip(curve, curve[1:], strict=False):
        assert abs(b.speed - a.speed) <= 0.08 + 1e-4

    est = estimate_pacing_savings(10000, segments, cfg)
    assert est.paced_duration_ms < est.orig_duration_ms
    assert est.time_saved_ms > 0
    assert est.preserved_breath_ms >= MIN_BREATH_FLOOR_MS


def test_resolve_effective_config_3_layer_precedence() -> None:
    resolved = resolve_effective_config(
        global_settings={
            "pacing": {"base_speed": 1.15, "pause_floor_ms": 250},
            "car_export": {"audio_bitrate_kbps": 96},
        },
        channel_preset={
            "channel_preset_id": "pre_tamil_dushyanth",
            "keyterm_pack_id": "ktp_vaishnava_tamil",
            "pacing": {"base_speed": 1.25},
        },
        quick_preset={
            "pacing": {"base_speed": 1.40},
        },
        video_overrides={
            "pacing": {"pause_floor_ms": 300},
            "chapter_range_start_ms": 10_000,
        },
    )
    assert resolved.channel_preset_id == "pre_tamil_dushyanth"
    assert resolved.keyterm_pack_id == "ktp_vaishnava_tamil"
    assert resolved.car_export.audio_bitrate_kbps == 96
    assert resolved.pacing.base_speed == 1.40  # quick_preset overrode channel_preset & global
    assert resolved.pacing.pause_floor_ms == 300  # video_overrides overrode global
    assert resolved.chapter_range_start_ms == 10_000

    # Validate CarExportConfig strict Literal bitrate constraint
    with pytest.raises(ValidationError):
        CarExportConfig(audio_bitrate_kbps=112)  # type: ignore[arg-type]
