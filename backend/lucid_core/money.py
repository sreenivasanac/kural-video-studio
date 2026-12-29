"""Prices and cost estimates in integer micro-USD (1 USD = 1,000,000). Charges round up."""

from __future__ import annotations

import math
from decimal import ROUND_CEILING, Decimal

MICRO = 1_000_000
# Sarvam saaras:v4 at Rs 30/hour of audio, measured in docs/research/sarvam-spike-results.md.
SARVAM_MICRO_USD_PER_MINUTE = 5_167
# Gemini audio is 32 tokens/s; low-resolution video adds 66 tokens per sampled frame.
GEMINI_AUDIO_TOKENS_PER_SEC = 32
GEMINI_FRAME_TOKENS = 66
SPOKEN_TOKENS_PER_SEC = 5  # generous for fast English or Tamil written out as JSON


def usd_to_micro_usd(usd: str | float | Decimal) -> int:
    return int((Decimal(str(usd)) * MICRO).to_integral_value(ROUND_CEILING))


def token_cost(price: tuple[float, float], tokens_in: int, tokens_out: int) -> int:
    """`price` is USD per million tokens (input, output), i.e. micro-USD per token."""
    total = Decimal(str(price[0])) * tokens_in + Decimal(str(price[1])) * tokens_out
    return int(total.to_integral_value(ROUND_CEILING))


def text_tokens(text: str) -> int:
    """Upper-side token estimate: English is about 4 characters a token, Indic scripts about 2."""
    wide = sum(1 for char in text if ord(char) > 0x7F)
    return math.ceil((len(text) - wide) / 3.5 + wide / 1.5)


def sarvam_cost(seconds: float) -> int:
    return math.ceil(seconds / 60 * SARVAM_MICRO_USD_PER_MINUTE)


def gemini_media_cost(price: tuple[float, float], seconds: float, fps: float = 0) -> int:
    per_second = GEMINI_AUDIO_TOKENS_PER_SEC + GEMINI_FRAME_TOKENS * fps
    return token_cost(
        price, math.ceil(seconds * per_second) + 500, math.ceil(seconds * SPOKEN_TOKENS_PER_SEC)
    )
