"""Pluggable ASR router, protocols, and lazy per-chapter script transformation helper."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from kural_core.contracts import (
    ASRMode,
    MediaRef,
    TimestampGranularity,
    TranscriptSegmentContract,
)
from kural_core.models import TranscriptSegment

TransformTargetScript = Literal["native", "translit", "english"]


@dataclass(slots=True)
class ASROptions:
    """Parameters passed to any ASR provider adapter."""

    mode: ASRMode = "codemix"
    language_code: str = "unknown"
    keyterms: list[str] = field(default_factory=list)
    diarize: bool = False
    raw_captions: str | None = None
    captions_format: Literal["json3", "vtt"] = "json3"


@dataclass(slots=True)
class TranscriptDraft:
    """Normalized output returned by an ASR adapter before DB persistence."""

    provider: str
    mode: ASRMode
    language_code: str | None
    timestamp_granularity: TimestampGranularity
    diarized: bool
    segments: list[TranscriptSegmentContract]
    cost_usd_micros: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class ASRProvider(Protocol):
    """Protocol implemented by all ASR engines."""

    id: str
    supports_keyterms: bool
    supports_diarization: bool
    max_sync_duration_sec: int

    def is_available(self) -> bool:
        ...

    def estimate_cost_micros(self, duration_sec: int, opts: ASROptions) -> int:
        ...

    async def transcribe(self, audio: MediaRef, opts: ASROptions) -> TranscriptDraft:
        ...


class ASRRouter:
    """Routes transcription requests across an ordered provider fallback chain."""

    def __init__(self, providers: dict[str, ASRProvider] | None = None) -> None:
        self._providers: dict[str, ASRProvider] = dict(providers or {})

    def register(self, provider: ASRProvider) -> None:
        self._providers[provider.id] = provider

    def get(self, provider_id: str) -> ASRProvider | None:
        return self._providers.get(provider_id)

    def list_providers(self) -> list[dict[str, Any]]:
        return [
            {
                "id": p.id,
                "available": p.is_available(),
                "supports_keyterms": p.supports_keyterms,
                "supports_diarization": p.supports_diarization,
                "max_sync_duration_sec": p.max_sync_duration_sec,
            }
            for p in self._providers.values()
        ]

    async def transcribe(
        self,
        audio: MediaRef,
        opts: ASROptions,
        *,
        provider_chain: list[str],
    ) -> TranscriptDraft:
        errors: list[str] = []
        for provider_id in provider_chain:
            provider = self._providers.get(provider_id)
            if provider is None:
                errors.append(f"{provider_id}: not registered")
                continue
            if not provider.is_available():
                errors.append(f"{provider_id}: unavailable")
                continue
            try:
                return await provider.transcribe(audio, opts)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{provider_id}: {exc}")
                continue
        raise RuntimeError("All ASR providers in chain failed: " + "; ".join(errors))


TransformFn = Callable[[list[str], TransformTargetScript, list[str]], Awaitable[list[str]]]


async def _default_script_transform(
    texts: list[str], target_script: TransformTargetScript, keyterms: list[str]
) -> list[str]:
    """Deterministic fallback transformer when no live LLM transformer is passed."""
    _ = keyterms
    if target_script == "translit":
        return texts
    if target_script == "english":
        return texts
    return texts


async def transform_chapter_script(
    session: AsyncSession,
    *,
    transcript_id: str,
    target_script: TransformTargetScript,
    start_ms: int | None = None,
    end_ms: int | None = None,
    keyterms: list[str] | None = None,
    transformer: TransformFn | None = None,
) -> list[TranscriptSegment]:
    """Lazily transform segments in a chapter range to ``native``/``translit``/``english`` and cache in DB.

    Segments that already have the requested column populated are reused with zero extra compute.
    """
    column_name = f"text_{target_script}"
    stmt = (
        select(TranscriptSegment)
        .where(TranscriptSegment.transcript_id == transcript_id)
        .order_by(TranscriptSegment.seq.asc())
    )
    if start_ms is not None:
        stmt = stmt.where(TranscriptSegment.end_ms >= start_ms)
    if end_ms is not None:
        stmt = stmt.where(TranscriptSegment.start_ms <= end_ms)

    segments = list((await session.scalars(stmt)).all())
    missing = [seg for seg in segments if not getattr(seg, column_name)]
    if missing:
        fn = transformer or _default_script_transform
        transformed = await fn(
            [seg.text_codemix for seg in missing],
            target_script,
            keyterms or [],
        )
        if len(transformed) != len(missing):
            raise RuntimeError(
                f"Script transformer returned {len(transformed)} items for {len(missing)} segments."
            )
        for seg, value in zip(missing, transformed, strict=True):
            setattr(seg, column_name, value)
        await session.commit()

    return segments
