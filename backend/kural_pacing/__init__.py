"""Kural Pacing package — pure-Python breath-safe EDL, time maps, and syllable-rate curves."""

from kural_pacing.planner import (
    MIN_BREATH_FLOOR_MS,
    AdaptiveSpeedPoint,
    EDLSegment,
    PacingEstimate,
    SpeechInterval,
    build_edl_from_intervals,
    compute_adaptive_curve,
    compute_time_map,
    count_syllables,
    estimate_pacing_savings,
    map_orig_to_paced,
    map_paced_to_orig,
)

__all__ = [
    "MIN_BREATH_FLOOR_MS",
    "AdaptiveSpeedPoint",
    "EDLSegment",
    "PacingEstimate",
    "SpeechInterval",
    "build_edl_from_intervals",
    "compute_adaptive_curve",
    "compute_time_map",
    "count_syllables",
    "estimate_pacing_savings",
    "map_orig_to_paced",
    "map_paced_to_orig",
]
