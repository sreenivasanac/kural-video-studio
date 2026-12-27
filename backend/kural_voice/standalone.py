"""Standalone FastAPI app factory for ``kural_voice`` (proves zero-rewrite splittability).

HARD BOUNDARY: imports ONLY stdlib, third-party, ``kural_voice.*``, and ``kural_core.contracts``.
"""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import FastAPI
from ulid import ULID

from kural_core.contracts import (
    CostCategory,
    MediaRef,
    TranscriptContract,
    VoiceJobRecord,
    VoiceJobStatus,
    VoiceServiceDeps,
)
from kural_voice.router import create_voice_router


class InMemoryCostLedger:
    """In-memory ``CostLedgerPort`` for standalone mode and isolated tests."""

    def __init__(self, *, max_total_micros: int = 15_000_000) -> None:
        self.max_total_micros = max_total_micros
        self.entries: list[dict[str, object]] = []
        self.spent_micros = 0
        self._lock = asyncio.Lock()

    async def check_budget(
        self,
        estimated_cost_micros: int,
        *,
        video_id: str | None = None,
        is_preview: bool = False,
    ) -> tuple[bool, str | None]:
        _ = (video_id, is_preview)
        if self.spent_micros + estimated_cost_micros > self.max_total_micros:
            return False, "Standalone voice budget ceiling exceeded."
        return True, None

    async def record_entry(
        self,
        *,
        video_id: str | None,
        category: CostCategory,
        provider: str,
        units_consumed: float,
        unit_type: Literal["audio_sec", "tokens", "credits", "gpu_sec"],
        estimated_cost_micros: int,
        actual_cost_micros: int,
        is_preview: bool = False,
    ) -> str:
        async with self._lock:
            entry_id = str(ULID())
            self.entries.append(
                {
                    "id": entry_id,
                    "video_id": video_id,
                    "category": category,
                    "provider": provider,
                    "units_consumed": units_consumed,
                    "unit_type": unit_type,
                    "estimated_cost_micros": estimated_cost_micros,
                    "actual_cost_micros": actual_cost_micros,
                    "is_preview": is_preview,
                }
            )
            self.spent_micros += actual_cost_micros
            return entry_id

    async def reserve_entry(
        self,
        *,
        video_id: str | None,
        category: CostCategory,
        provider: str,
        units_estimated: float,
        unit_type: Literal["audio_sec", "tokens", "credits", "gpu_sec"],
        estimated_cost_micros: int,
        is_preview: bool = False,
    ) -> tuple[bool, str | None, str | None]:
        async with self._lock:
            if self.spent_micros + estimated_cost_micros > self.max_total_micros:
                return False, None, "Standalone voice budget ceiling exceeded."
            entry_id = str(ULID())
            self.entries.append(
                {
                    "id": entry_id,
                    "video_id": video_id,
                    "category": category,
                    "provider": provider,
                    "units_consumed": units_estimated,
                    "unit_type": unit_type,
                    "estimated_cost_micros": estimated_cost_micros,
                    "actual_cost_micros": estimated_cost_micros,
                    "is_preview": is_preview,
                }
            )
            self.spent_micros += estimated_cost_micros
            return True, entry_id, None

    async def reconcile_entry(
        self,
        entry_id: str,
        *,
        actual_cost_micros: int,
        units_consumed: float | None = None,
    ) -> None:
        async with self._lock:
            for entry in self.entries:
                if entry["id"] == entry_id:
                    prev = int(entry["actual_cost_micros"])  # type: ignore[arg-type]
                    new_val = max(0, actual_cost_micros)
                    entry["actual_cost_micros"] = new_val
                    if units_consumed is not None:
                        entry["units_consumed"] = units_consumed
                    self.spent_micros = max(0, self.spent_micros + (new_val - prev))
                    return


class InMemoryStorage:
    """In-memory ``StoragePort`` for standalone mode and isolated tests."""

    def __init__(self) -> None:
        self.assets: dict[str, bytes] = {}
        self.media: dict[str, MediaRef] = {}
        self.transcripts: dict[str, TranscriptContract] = {}

    async def get_media_ref(self, video_id: str) -> MediaRef | None:
        return self.media.get(video_id)

    async def get_transcript(self, video_id: str) -> TranscriptContract | None:
        return self.transcripts.get(video_id)

    async def save_asset(self, relative_path: str, content: bytes) -> str:
        self.assets[relative_path] = content
        return relative_path

    async def asset_exists(self, relative_path: str) -> bool:
        return relative_path in self.assets

    async def read_asset(self, relative_path: str) -> bytes | None:
        return self.assets.get(relative_path)


class InMemoryJobStore:
    """In-memory ``JobStatusPort`` enforcing the same preview/confirm invariant as SQLite CHECK."""

    def __init__(self) -> None:
        self.jobs: dict[str, VoiceJobRecord] = {}

    @staticmethod
    def _enforce_invariant(job: VoiceJobRecord) -> None:
        if job.status in {"confirmed_queued", "running", "completed"} and (
            not job.preview_asset_path or job.confirmed_at is None
        ):
            raise ValueError(
                "Voice job cannot enter confirmed_queued/running/completed without preview_asset_path and confirmed_at."
            )

    async def create_voice_job(self, job: VoiceJobRecord) -> VoiceJobRecord:
        self._enforce_invariant(job)
        self.jobs[job.id] = job
        return job

    async def get_voice_job(self, job_id: str) -> VoiceJobRecord | None:
        return self.jobs.get(job_id)

    async def list_voice_jobs(self, video_id: str | None = None) -> list[VoiceJobRecord]:
        items = list(self.jobs.values())
        if video_id is not None:
            items = [j for j in items if j.video_id == video_id]
        return sorted(items, key=lambda j: j.created_at, reverse=True)

    async def update_voice_job(self, job: VoiceJobRecord) -> VoiceJobRecord:
        self._enforce_invariant(job)
        self.jobs[job.id] = job
        return job

    async def compare_and_swap_voice_job(
        self, expected_status: VoiceJobStatus, job: VoiceJobRecord
    ) -> bool:
        existing = self.jobs.get(job.id)
        if existing is None or existing.status != expected_status:
            return False
        self._enforce_invariant(job)
        self.jobs[job.id] = job
        return True


def create_standalone_app(deps: VoiceServiceDeps | None = None) -> FastAPI:
    """Boot ``kural_voice`` as a completely standalone FastAPI microservice."""
    resolved_deps = deps or VoiceServiceDeps(
        cost_ledger=InMemoryCostLedger(),
        storage=InMemoryStorage(),
        jobs=InMemoryJobStore(),
    )
    app = FastAPI(title="Kural Voice Studio (Standalone)", version="0.1.0")
    app.state.voice_deps = resolved_deps

    @app.get("/health")
    async def standalone_health() -> dict[str, str]:
        return {"status": "ok", "service": "kural_voice"}

    app.include_router(create_voice_router(resolved_deps), prefix="/api/voice")
    return app
