"""Cost estimation for Voice accent conversion & opt-in serverless GPU lip-sync providers.

HARD BOUNDARY: imports ONLY stdlib, third-party, and ``kural_core.contracts``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from kural_core.contracts import CostEstimate, usd_to_micros

AudioVoiceProviderId = Literal["elevenlabs_vc_v2", "krisp_ac", "sarvam_dub", "fish_s2_pro"]
LipsyncProviderId = Literal["musetalk_1_5", "heygen"]


@dataclass(frozen=True, slots=True)
class VoiceProviderSpec:
    id: str
    display_name: str
    kind: Literal["audio", "lipsync"]
    usd_per_minute: float
    unit_type: Literal["audio_sec", "credits", "gpu_sec"]
    description: str
    supports_sliders: bool = False


VOICE_PROVIDERS: dict[str, VoiceProviderSpec] = {
    "elevenlabs_vc_v2": VoiceProviderSpec(
        id="elevenlabs_vc_v2",
        display_name="ElevenLabs Voice Changer v2",
        kind="audio",
        usd_per_minute=0.18,
        unit_type="credits",
        description="48 kHz speech-to-speech with Accent/Melody/Cadence sliders preserving vocal identity.",
        supports_sliders=True,
    ),
    "krisp_ac": VoiceProviderSpec(
        id="krisp_ac",
        display_name="Krisp Accent Conversion",
        kind="audio",
        usd_per_minute=0.04,
        unit_type="audio_sec",
        description="Low-latency English-only accent smoothing.",
        supports_sliders=False,
    ),
    "sarvam_dub": VoiceProviderSpec(
        id="sarvam_dub",
        display_name="Sarvam Dub",
        kind="audio",
        usd_per_minute=0.12,
        unit_type="audio_sec",
        description="Speaker-preserving Indic <-> English dubbing with native duration control.",
        supports_sliders=False,
    ),
    "fish_s2_pro": VoiceProviderSpec(
        id="fish_s2_pro",
        display_name="Fish Audio S2.1 Pro",
        kind="audio",
        usd_per_minute=0.10,
        unit_type="audio_sec",
        description="5-second speaker voice cloning with word-level pacing control.",
        supports_sliders=False,
    ),
}

LIPSYNC_PROVIDERS: dict[str, VoiceProviderSpec] = {
    "musetalk_1_5": VoiceProviderSpec(
        id="musetalk_1_5",
        display_name="MuseTalk 1.5 (Modal/RunPod L4 GPU, MIT)",
        kind="lipsync",
        usd_per_minute=0.06,  # ~$0.03-$0.08 per talking-head minute on L4
        unit_type="gpu_sec",
        description="Open-source MIT lip-sync with talking-head pre-filter skipping slides/b-roll.",
    ),
    "heygen": VoiceProviderSpec(
        id="heygen",
        display_name="HeyGen Video Translate",
        kind="lipsync",
        usd_per_minute=0.81,  # Speed tier $0.81/min (Precision $1.50/min)
        unit_type="audio_sec",
        description="Turnkey commercial video lip-sync (recommended for short clips).",
    ),
}


def estimate_voice_cost(
    *,
    audio_provider: str,
    duration_sec: float,
    lipsync_provider: str | None = None,
    talking_head_ratio: float = 0.60,
    heygen_precision: bool = False,
    is_preview: bool = False,
) -> CostEstimate:
    """Compute conservative upper-bound cost in integer microdollars for Voice + optional Lip-Sync."""
    if audio_provider not in VOICE_PROVIDERS:
        raise ValueError(
            f"Unknown audio_provider '{audio_provider}'. Allowed: {sorted(VOICE_PROVIDERS)}"
        )
    if lipsync_provider is not None and lipsync_provider not in LIPSYNC_PROVIDERS:
        raise ValueError(
            f"Unknown lipsync_provider '{lipsync_provider}'. Allowed: {sorted(LIPSYNC_PROVIDERS)}"
        )

    safe_duration = max(1.0, float(duration_sec))
    minutes = safe_duration / 60.0
    audio_spec = VOICE_PROVIDERS[audio_provider]
    audio_micros = int(math.ceil(minutes * usd_to_micros(audio_spec.usd_per_minute)))

    lipsync_micros = 0
    clamped_ratio = max(0.05, min(1.0, talking_head_ratio))
    if lipsync_provider is not None:
        ls_spec = LIPSYNC_PROVIDERS[lipsync_provider]
        if lipsync_provider == "musetalk_1_5":
            # Only talking-head segments hit GPU; slides/b-roll pass through untouched.
            eff_minutes = minutes * clamped_ratio
            lipsync_micros = int(math.ceil(eff_minutes * usd_to_micros(ls_spec.usd_per_minute)))
        elif lipsync_provider == "heygen":
            rate = 1.50 if heygen_precision else ls_spec.usd_per_minute
            lipsync_micros = int(math.ceil(minutes * usd_to_micros(rate)))

    total_micros = audio_micros + lipsync_micros
    category: Literal["voice_audio", "voice_lipsync"] = (
        "voice_lipsync" if lipsync_provider is not None else "voice_audio"
    )
    provider_label = (
        f"{audio_provider}+{lipsync_provider}" if lipsync_provider else audio_provider
    )
    units_est = (
        round(minutes * 1000.0, 2)
        if audio_spec.unit_type == "credits" and lipsync_provider is None
        else round(safe_duration, 2)
    )
    unit_type: Literal["audio_sec", "credits", "gpu_sec"] = (
        "gpu_sec"
        if lipsync_provider == "musetalk_1_5"
        else ("credits" if audio_spec.unit_type == "credits" and lipsync_provider is None else "audio_sec")
    )

    return CostEstimate(
        category=category,
        provider=provider_label,
        units_estimated=units_est,
        unit_type=unit_type,
        estimated_cost_micros=total_micros,
        is_preview=is_preview,
        breakdown={
            "duration_sec": round(safe_duration, 2),
            "audio_provider": audio_provider,
            "audio_cost_micros": audio_micros,
            "lipsync_provider": lipsync_provider,
            "lipsync_cost_micros": lipsync_micros,
            "talking_head_ratio": clamped_ratio if lipsync_provider == "musetalk_1_5" else None,
        },
    )
