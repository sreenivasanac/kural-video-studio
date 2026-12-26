"""Pure-Python breath-safe EDL planner, monotonic time-map, and Tier C adaptive cadence curve.

Core principle (DESIGN_PLAN §6):
- Never cut pauses to 0 ms. Always preserve ``150–500 ms`` natural breaths.
- Compress excess dead air smoothly (never abrupt digital zero) and preserve strict
  monotonicity of ``orig_ms <-> paced_ms`` so transcript click-to-seek stays within <= 50 ms.
"""

from __future__ import annotations

import math
import re
from typing import Literal

from pydantic import BaseModel, Field

from kural_core.contracts import PacingConfig, TranscriptSegmentContract

MIN_BREATH_FLOOR_MS = 150
MAX_BREATH_FLOOR_MS = 500
ADAPTIVE_WINDOW_MS = 2000
ADAPTIVE_FRAME_MS = 500
ADAPTIVE_MAX_SLEW_PER_SEC = 0.15

_LATIN_VOWEL_GROUP_RE = re.compile(r"[aeiouy]+", re.IGNORECASE)
# Devanagari & Tamil independent vowels + dependent vowel signs (matras / uyirmei)
_INDIC_NUCLEUS_RE = re.compile(r"[\u0904-\u0914\u093E-\u094C\u0B85-\u0B94\u0BBE-\u0BCC]")
_INDIC_CONSONANT_RE = re.compile(r"[\u0915-\u0939\u0B95-\u0BB9]")


class SpeechInterval(BaseModel):
    """Detected or transcript-derived speech interval in original milliseconds."""

    start_ms: int = Field(..., ge=0)
    end_ms: int = Field(..., ge=0)


class EDLSegment(BaseModel):
    """Single contiguous Edit Decision List segment mapping original -> paced timeline."""

    orig_start_ms: int = Field(..., ge=0)
    orig_end_ms: int = Field(..., ge=0)
    paced_start_ms: int = Field(..., ge=0)
    paced_end_ms: int = Field(..., ge=0)
    kind: Literal["speech", "breath", "silence"]
    speed: float = Field(..., gt=0.0)


class AdaptiveSpeedPoint(BaseModel):
    """Tier C syllable-rate-adaptive speed control point (0.5 s cadence frame)."""

    orig_ms: int = Field(..., ge=0)
    speed: float = Field(..., gt=0.0)
    syllables_per_sec: float = Field(..., ge=0.0)


class PacingEstimate(BaseModel):
    """Complete pacing plan and time-savings estimate."""

    orig_duration_ms: int = Field(..., ge=0)
    paced_duration_ms: int = Field(..., ge=0)
    time_saved_ms: int = Field(..., ge=0)
    savings_pct: float = Field(..., ge=0.0, le=100.0)
    speech_ms: int = Field(..., ge=0)
    preserved_breath_ms: int = Field(..., ge=0)
    compressed_silence_ms: int = Field(..., ge=0)
    effective_speed: float = Field(..., gt=0.0)
    segments: list[EDLSegment] = Field(default_factory=list)
    time_map: list[list[int]] = Field(default_factory=list)
    adaptive_curve: list[AdaptiveSpeedPoint] = Field(default_factory=list)


def count_syllables(text: str) -> int:
    """Estimate syllable count across Latin English and Devanagari/Tamil aksharas."""
    if not text or not text.strip():
        return 0
    total = 0
    for token in re.findall(r"[\w\u0900-\u097F\u0B80-\u0BFF]+", text, flags=re.UNICODE):
        if _INDIC_CONSONANT_RE.search(token) or _INDIC_NUCLEUS_RE.search(token):
            # In Devanagari/Tamil abugidas, vowel nuclei + bare consonants approximate akshara count.
            nuclei = len(_INDIC_NUCLEUS_RE.findall(token))
            consonants = len(_INDIC_CONSONANT_RE.findall(token))
            total += max(1, max(nuclei, int(round(consonants * 0.75))))
        else:
            word = token.lower()
            groups = _LATIN_VOWEL_GROUP_RE.findall(word)
            count = len(groups)
            if word.endswith("e") and count > 1 and not word.endswith("le"):
                count -= 1
            total += max(1, count)
    return total


def _normalize_intervals(intervals: list[SpeechInterval], duration_ms: int) -> list[SpeechInterval]:
    """Sort, clamp to ``[0, duration_ms]``, and merge overlapping speech intervals."""
    clamped: list[SpeechInterval] = []
    for iv in intervals:
        s = max(0, min(duration_ms, iv.start_ms))
        e = max(s, min(duration_ms, iv.end_ms))
        if e > s:
            clamped.append(SpeechInterval(start_ms=s, end_ms=e))
    if not clamped:
        return []
    clamped.sort(key=lambda x: (x.start_ms, x.end_ms))
    merged: list[SpeechInterval] = [clamped[0]]
    for iv in clamped[1:]:
        prev = merged[-1]
        if iv.start_ms <= prev.end_ms:
            merged[-1] = SpeechInterval(start_ms=prev.start_ms, end_ms=max(prev.end_ms, iv.end_ms))
        else:
            merged.append(iv)
    return merged


def compute_adaptive_curve(
    segments: list[TranscriptSegmentContract],
    duration_ms: int,
    config: PacingConfig,
) -> list[AdaptiveSpeedPoint]:
    """Compute a temporally smoothed Tier C syllable-rate-adaptive speed curve (0.5 s frames).

    Formula (DESIGN_PLAN §6.3):
        s_raw(t) = clamp(R_target / r(t), s_min, s_max)
    Smoothed with exponential moving average (tau = 1.2 s) and slew-rate limit (0.15x / sec).
    """
    if duration_ms <= 0:
        return []

    # Build atomic timed syllable spans from words when available, else segments.
    spans: list[tuple[int, int, float]] = []
    for seg in segments:
        if seg.words:
            for word in seg.words:
                dur = max(1, word.e - word.s)
                spans.append((word.s, word.s + dur, float(count_syllables(word.w))))
        else:
            dur = max(1, seg.end_ms - seg.start_ms)
            spans.append((seg.start_ms, seg.start_ms + dur, float(count_syllables(seg.text_codemix))))

    half_win = ADAPTIVE_WINDOW_MS // 2
    dt_sec = ADAPTIVE_FRAME_MS / 1000.0
    alpha = 1.0 - math.exp(-dt_sec / 1.2)
    max_delta = ADAPTIVE_MAX_SLEW_PER_SEC * dt_sec

    s_min = config.adaptive_min_speed
    s_max = max(s_min, config.adaptive_max_speed)
    r_target = config.target_syllables_per_sec
    fallback_speed = max(s_min, min(s_max, config.base_speed))

    raw_points: list[tuple[int, float, float]] = []
    t = 0
    while t <= duration_ms:
        w_start = max(0, t - half_win)
        w_end = min(duration_ms, t + half_win)
        syl_sum = 0.0
        speech_ms = 0.0
        for s_start, s_end, syls in spans:
            if s_end <= w_start or s_start >= w_end:
                continue
            ov_start = max(w_start, s_start)
            ov_end = min(w_end, s_end)
            ov_dur = ov_end - ov_start
            if ov_dur > 0:
                frac = ov_dur / max(1, s_end - s_start)
                syl_sum += syls * frac
                speech_ms += ov_dur

        if speech_ms >= 200.0 and syl_sum > 0.0:
            rate = syl_sum / (speech_ms / 1000.0)
            s_raw = max(s_min, min(s_max, r_target / max(rate, 0.5)))
        else:
            rate = r_target / max(fallback_speed, 0.5)
            s_raw = fallback_speed
        raw_points.append((t, s_raw, round(rate, 3)))
        t += ADAPTIVE_FRAME_MS

    # Forward EMA + slew-rate clamp so transitions stay completely seamless.
    curve: list[AdaptiveSpeedPoint] = []
    prev_speed = raw_points[0][1] if raw_points else fallback_speed
    for idx, (orig_ms, s_raw, rate) in enumerate(raw_points):
        if idx == 0:
            smoothed = s_raw
        else:
            ema = prev_speed + alpha * (s_raw - prev_speed)
            delta = max(-max_delta, min(max_delta, ema - prev_speed))
            smoothed = max(s_min, min(s_max, prev_speed + delta))
        prev_speed = smoothed
        curve.append(
            AdaptiveSpeedPoint(
                orig_ms=orig_ms,
                speed=round(smoothed, 4),
                syllables_per_sec=rate,
            )
        )
    return curve


def _lookup_adaptive_speed(
    curve: list[AdaptiveSpeedPoint] | None, orig_start_ms: int, orig_end_ms: int, default_speed: float
) -> float:
    if not curve:
        return default_speed
    mid_ms = (orig_start_ms + orig_end_ms) // 2
    idx = min(len(curve) - 1, max(0, mid_ms // ADAPTIVE_FRAME_MS))
    return curve[idx].speed


def build_edl_from_intervals(
    speech_intervals: list[SpeechInterval],
    duration_ms: int,
    config: PacingConfig,
    adaptive_curve: list[AdaptiveSpeedPoint] | None = None,
) -> list[EDLSegment]:
    """Construct a breath-safe, strictly monotonic EDL covering ``[0, duration_ms]``.

    - Every pause ``<= pause_floor_ms`` is kept uncut at ``1.0x`` as ``breath``.
    - Every pause ``> pause_floor_ms`` preserves ``pause_floor_ms`` (>= 150 ms) at ``1.0x``
      as natural breath and compresses only the excess dead air at ``config.silence_speed``.
    """
    if duration_ms <= 0:
        return []

    pause_floor_ms = max(MIN_BREATH_FLOOR_MS, min(MAX_BREATH_FLOOR_MS, config.pause_floor_ms))
    intervals = _normalize_intervals(speech_intervals, duration_ms)
    if not intervals:
        # Pure silence fallback: keep pause_floor_ms breath + compress rest.
        intervals = [SpeechInterval(start_ms=0, end_ms=duration_ms)]

    edl: list[EDLSegment] = []
    paced_cursor = 0.0
    orig_cursor = 0

    def _emit_pause(gap_start: int, gap_end: int) -> None:
        nonlocal paced_cursor
        gap_ms = gap_end - gap_start
        if gap_ms <= 0:
            return
        if gap_ms <= pause_floor_ms:
            # Keep natural breath untouched (1.0x)
            p_start = int(round(paced_cursor))
            paced_cursor += float(gap_ms)
            p_end = max(p_start + 1, int(round(paced_cursor)))
            edl.append(
                EDLSegment(
                    orig_start_ms=gap_start,
                    orig_end_ms=gap_end,
                    paced_start_ms=p_start,
                    paced_end_ms=p_end,
                    kind="breath",
                    speed=1.0,
                )
            )
            return

        # Preserve exact natural breath floor (>= 150 ms) at 1.0x, split around excess silence.
        lead_breath = pause_floor_ms // 2
        trail_breath = pause_floor_ms - lead_breath
        excess_start = gap_start + lead_breath
        excess_end = gap_end - trail_breath

        # 1. Trailing breath after previous speech
        p0 = int(round(paced_cursor))
        paced_cursor += float(lead_breath)
        p1 = max(p0 + 1, int(round(paced_cursor)))
        edl.append(
            EDLSegment(
                orig_start_ms=gap_start,
                orig_end_ms=excess_start,
                paced_start_ms=p0,
                paced_end_ms=p1,
                kind="breath",
                speed=1.0,
            )
        )

        # 2. Compressed excess silence (keeps ambient room tone smooth)
        excess_ms = excess_end - excess_start
        if excess_ms > 0:
            s_p0 = p1
            paced_cursor += excess_ms / config.silence_speed
            s_p1 = max(s_p0 + 1, int(round(paced_cursor)))
            edl.append(
                EDLSegment(
                    orig_start_ms=excess_start,
                    orig_end_ms=excess_end,
                    paced_start_ms=s_p0,
                    paced_end_ms=s_p1,
                    kind="silence",
                    speed=config.silence_speed,
                )
            )
            p1 = s_p1

        # 3. Leading inhale breath before next speech onset
        b_p0 = p1
        paced_cursor += float(trail_breath)
        b_p1 = max(b_p0 + 1, int(round(paced_cursor)))
        edl.append(
            EDLSegment(
                orig_start_ms=excess_end,
                orig_end_ms=gap_end,
                paced_start_ms=b_p0,
                paced_end_ms=b_p1,
                kind="breath",
                speed=1.0,
            )
        )

    for iv in intervals:
        if iv.start_ms > orig_cursor:
            _emit_pause(orig_cursor, iv.start_ms)

        speech_dur = iv.end_ms - iv.start_ms
        if speech_dur > 0:
            speed = (
                _lookup_adaptive_speed(adaptive_curve, iv.start_ms, iv.end_ms, config.base_speed)
                if config.adaptive_curve_enabled and adaptive_curve
                else config.base_speed
            )
            p_start = edl[-1].paced_end_ms if edl else int(round(paced_cursor))
            paced_cursor = max(paced_cursor, float(p_start)) + (speech_dur / speed)
            p_end = max(p_start + 1, int(round(paced_cursor)))
            edl.append(
                EDLSegment(
                    orig_start_ms=iv.start_ms,
                    orig_end_ms=iv.end_ms,
                    paced_start_ms=p_start,
                    paced_end_ms=p_end,
                    kind="speech",
                    speed=round(speed, 4),
                )
            )
        orig_cursor = iv.end_ms

    if orig_cursor < duration_ms:
        _emit_pause(orig_cursor, duration_ms)

    return edl


def compute_time_map(edl: list[EDLSegment]) -> list[list[int]]:
    """Build strictly monotonic piecewise-linear ``[[orig_ms, paced_ms], ...]`` anchors."""
    if not edl:
        return [[0, 0]]
    points: list[list[int]] = [[edl[0].orig_start_ms, edl[0].paced_start_ms]]
    for seg in edl:
        last_o, last_p = points[-1]
        if seg.orig_start_ms > last_o and seg.paced_start_ms >= last_p:
            points.append([seg.orig_start_ms, max(last_p + 1, seg.paced_start_ms)])
            last_o, last_p = points[-1]
        if seg.orig_end_ms > last_o:
            next_p = max(last_p + 1, seg.paced_end_ms)
            points.append([seg.orig_end_ms, next_p])
    return points


def map_orig_to_paced(time_map: list[list[int]], orig_ms: int) -> int:
    """Map an original video timestamp (ms) to the corresponding paced timeline timestamp (ms)."""
    if not time_map:
        return max(0, orig_ms)
    if orig_ms <= time_map[0][0]:
        return time_map[0][1]
    if orig_ms >= time_map[-1][0]:
        return time_map[-1][1]

    lo, hi = 0, len(time_map) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if time_map[mid][0] <= orig_ms:
            lo = mid
        else:
            hi = mid

    o0, p0 = time_map[lo]
    o1, p1 = time_map[hi]
    if o1 == o0:
        return p0
    frac = (orig_ms - o0) / (o1 - o0)
    return int(round(p0 + frac * (p1 - p0)))


def map_paced_to_orig(time_map: list[list[int]], paced_ms: int) -> int:
    """Inverse-map a paced timeline timestamp (ms) back to original video time (ms)."""
    if not time_map:
        return max(0, paced_ms)
    if paced_ms <= time_map[0][1]:
        return time_map[0][0]
    if paced_ms >= time_map[-1][1]:
        return time_map[-1][0]

    lo, hi = 0, len(time_map) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if time_map[mid][1] <= paced_ms:
            lo = mid
        else:
            hi = mid

    o0, p0 = time_map[lo]
    o1, p1 = time_map[hi]
    if p1 == p0:
        return o0
    frac = (paced_ms - p0) / (p1 - p0)
    return int(round(o0 + frac * (o1 - o0)))


def estimate_pacing_savings(
    duration_ms: int,
    segments: list[TranscriptSegmentContract],
    config: PacingConfig,
) -> PacingEstimate:
    """Estimate pacing time savings, breath-safe EDL, time map, and optional adaptive curve."""
    if duration_ms <= 0:
        return PacingEstimate(
            orig_duration_ms=0,
            paced_duration_ms=0,
            time_saved_ms=0,
            savings_pct=0.0,
            speech_ms=0,
            preserved_breath_ms=0,
            compressed_silence_ms=0,
            effective_speed=1.0,
        )

    intervals = [
        SpeechInterval(start_ms=seg.start_ms, end_ms=seg.end_ms)
        for seg in segments
        if seg.end_ms > seg.start_ms
    ]
    if not intervals:
        intervals = [SpeechInterval(start_ms=0, end_ms=duration_ms)]

    adaptive_curve = (
        compute_adaptive_curve(segments, duration_ms, config)
        if config.adaptive_curve_enabled and segments
        else []
    )
    edl = build_edl_from_intervals(intervals, duration_ms, config, adaptive_curve=adaptive_curve)
    time_map = compute_time_map(edl)

    paced_duration_ms = time_map[-1][1] if time_map else duration_ms
    time_saved_ms = max(0, duration_ms - paced_duration_ms)
    savings_pct = round((time_saved_ms / duration_ms) * 100.0, 2) if duration_ms > 0 else 0.0

    speech_ms = sum(s.orig_end_ms - s.orig_start_ms for s in edl if s.kind == "speech")
    preserved_breath_ms = sum(s.paced_end_ms - s.paced_start_ms for s in edl if s.kind == "breath")
    compressed_silence_ms = sum(s.paced_end_ms - s.paced_start_ms for s in edl if s.kind == "silence")
    effective_speed = round(duration_ms / max(1, paced_duration_ms), 3)

    return PacingEstimate(
        orig_duration_ms=duration_ms,
        paced_duration_ms=paced_duration_ms,
        time_saved_ms=time_saved_ms,
        savings_pct=savings_pct,
        speech_ms=speech_ms,
        preserved_breath_ms=preserved_breath_ms,
        compressed_silence_ms=compressed_silence_ms,
        effective_speed=effective_speed,
        segments=edl,
        time_map=time_map,
        adaptive_curve=adaptive_curve,
    )
