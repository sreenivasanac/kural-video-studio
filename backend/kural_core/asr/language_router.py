"""Optional Kikiwake 1.5 s spoken-language pre-router for Indic/English ASR routing."""

from __future__ import annotations

import importlib
import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class LanguageDetectionResult:
    """Result from a lightweight spoken-language identification pre-pass."""

    language_code: str
    confidence: float
    engine: str = "kikiwake"
    available: bool = False


class KikiwakeLanguageRouter:
    """Gracefully wraps optional local Kikiwake runtime; falls back to ``unknown`` if absent."""

    _MODULE_CANDIDATES = ("kikiwake", "haku_kikiwake")

    def __init__(self, *, module_name: str | None = None) -> None:
        self._module_name = module_name

    def _find_module(self) -> str | None:
        candidates = (self._module_name,) if self._module_name else self._MODULE_CANDIDATES
        for name in candidates:
            if not name:
                continue
            if name in sys.modules:
                return name
            try:
                if importlib.util.find_spec(name) is not None:
                    return name
            except ValueError:
                continue
        return None

    def is_available(self) -> bool:
        return self._find_module() is not None

    def detect(
        self, audio_path: str | Path | None, *, sample_sec: float = 1.5
    ) -> LanguageDetectionResult:
        """Identify spoken language from the opening ``sample_sec`` window of ``audio_path``."""
        if not audio_path:
            return LanguageDetectionResult("unknown", 0.0, available=self.is_available())
        path = Path(audio_path)
        mod_name = self._find_module()
        if mod_name is None or not path.is_file():
            return LanguageDetectionResult("unknown", 0.0, available=mod_name is not None)

        try:
            mod = importlib.import_module(mod_name)
            detect_fn = getattr(mod, "detect_language", None) or getattr(mod, "detect", None)
            if not callable(detect_fn):
                return LanguageDetectionResult("unknown", 0.0, available=True)
            raw = detect_fn(str(path), sample_sec=sample_sec)
            if isinstance(raw, tuple) and len(raw) >= 2:
                lang_code, conf = str(raw[0] or "unknown"), float(raw[1] or 0.0)
            elif isinstance(raw, dict):
                lang_code = str(raw.get("language_code") or raw.get("lang") or "unknown")
                conf = float(raw.get("confidence") or 0.0)
            else:
                lang_code, conf = str(raw or "unknown"), 0.5
            return LanguageDetectionResult(
                language_code=lang_code,
                confidence=max(0.0, min(1.0, conf)),
                engine="kikiwake",
                available=True,
            )
        except Exception:  # noqa: BLE001
            return LanguageDetectionResult("unknown", 0.0, available=True)
