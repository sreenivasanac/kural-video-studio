"""Decide whether a talk is Tamil, Hindi or Sanskrit-heavy.

Sarvam answers "en-IN" for English talks full of Tamil or Sanskrit, so its language code alone
would hide the script switcher on exactly the talks that need it. Titles, channels and words from
the transcript are checked too, and the user can always override the answer.
"""

from __future__ import annotations

import re

NATIVE_LANGS = ("ta", "hi", "sa")

# Romanized words that rarely appear in ordinary English titles or speech.
_KEYWORDS = {
    "ta": "upanyasam upanyasa pravachanam thiruppavai tiruppavai divya prabandham pasuram "
    "azhwar alwar andal nammalvar thirukkural kural tamil perumal acharyan kamban "
    "ramanujar thiruvaimozhi tiruvaymoli velukkudi dushyanth",
    "hi": "hindi satsang kahani dohe chaupai ramcharitmanas",
    "sa": "sanskrit upanishad upanishads gita bhagavad aparokshanubhuti vivekachudamani "
    "mandukya brahma sutra sutras stotram subhashitam shloka shlokas advaita "
    "vedanta sarvapriyananda drg drsya viveka atman brahman",
}
KEYWORDS = {lang: frozenset(words.split()) for lang, words in _KEYWORDS.items()}
_HINDI_MARKERS = frozenset(
    ["है", "हैं", "का", "की", "के", "में", "और", "यह", "वह", "को", "से", "नहीं", "हिंदी"]
)
_SANSKRIT_MARKERS = frozenset(["संस्कृत", "श्लोक", "च", "अस्ति", "इति", "तत्", "एव"])


def _script_language(text: str, min_share: float = 0) -> str | None:
    """Tamil script means Tamil; Devanagari is Hindi or Sanskrit depending on its small words."""
    tamil = len(re.findall(r"[\u0B80-\u0BFF]", text))
    devanagari = len(re.findall(r"[\u0900-\u097F]", text))
    if max(tamil, devanagari) < max(5, len(text) * min_share):
        return None
    if tamil >= devanagari:
        return "ta"
    words = text.split()
    hindi = sum(word in _HINDI_MARKERS for word in words)
    sanskrit = sum(word in _SANSKRIT_MARKERS for word in words)
    return "sa" if sanskrit > hindi else "hi"


def _keyword_language(text: str, needed: int) -> str | None:
    words = re.findall(r"[a-z]+", text.lower())
    hits = {lang: sum(word in known for word in words) for lang, known in KEYWORDS.items()}
    best = max(hits, key=lambda lang: hits[lang])
    return best if hits[best] >= needed else None


def classify(title: str, channel: str = "", preset: str | None = None) -> str | None:
    """Best guess before transcription: "ta", "hi", "sa", or None for not Indic."""
    text = f"{title} {channel}"
    return preset or _script_language(text) or _keyword_language(text, needed=1)


def classify_transcript(code: str | None, text: str, guess: str | None) -> str | None:
    """Final answer once the words are known. `guess` is what `classify` said."""
    language = (code or "").split("-")[0]
    if language in NATIVE_LANGS:
        return language
    # A handful of quoted words in a long English talk is not enough on its own.
    needed = max(3, len(text.split()) // 400)
    return _script_language(text, min_share=0.05) or guess or _keyword_language(text, needed)
