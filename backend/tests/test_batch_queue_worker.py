"""Tests for playlist expansion, BatchQueueWorker, budget caps, retries, and daemon DB rollback."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kural_api.queue_worker import BatchQueueWorker
from kural_api.render_worker import RenderWorker
from kural_api.routers.daemon import DaemonHub
from kural_core.asr import ASROptions, ASRRouter, TranscriptDraft
from kural_core.config import AppSettings
from kural_core.contracts import MediaRef, TranscriptSegmentContract
from kural_core.ingestion import YtDlpWrapper
from kural_core.llm import LLMRouter
from kural_core.models import BatchQueue, BatchQueueItem, RenderJob, Summary, Video


class _StubMeteredASR:
    id = "sarvam:saaras:v4"
    supports_keyterms = True
    supports_diarization = True
    max_sync_duration_sec = 30

    def __init__(self, *, est_micros: int = 100_000, fail_times: int = 0) -> None:
        self.est_micros = est_micros
        self.fail_times = fail_times
        self.calls = 0

    def is_available(self) -> bool:
        return True

    def estimate_cost_micros(self, duration_sec: int, opts: ASROptions) -> int:
        _ = (duration_sec, opts)
        return self.est_micros

    async def transcribe(self, audio: MediaRef, opts: ASROptions) -> TranscriptDraft:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError(f"Transient failure #{self.calls}")
        return TranscriptDraft(
            provider=self.id,
            mode=opts.mode,
            language_code="ta-IN",
            timestamp_granularity="word",
            diarized=False,
            segments=[
                TranscriptSegmentContract(
                    seq=0,
                    start_ms=0,
                    end_ms=2500,
                    text_codemix=f"Vanakkam from {audio.video_id}",
                )
            ],
            cost_usd_micros=self.est_micros,
        )


class _StubYtDlp(YtDlpWrapper):
    def is_available(self) -> bool:
        return False


@pytest.mark.asyncio
async def test_expand_playlist_deduplicates_and_caps() -> None:
    lines = [
        json.dumps({"id": "vid00000001", "webpage_url": "https://www.youtube.com/watch?v=vid00000001"}),
        json.dumps({"id": "vid00000001", "url": "https://www.youtube.com/watch?v=vid00000001"}),
        json.dumps({"id": "vid00000002", "url": "vid00000002"}),
        json.dumps({"id": "vid00000003", "url": "https://www.youtube.com/watch?v=vid00000003"}),
    ]
    wrapper = YtDlpWrapper()
    with (
        patch.object(wrapper, "is_available", return_value=True),
        patch.object(wrapper, "_run", new=AsyncMock(return_value=(0, "\n".join(lines), ""))),
    ):
        result = await wrapper.expand_playlist("https://www.youtube.com/playlist?list=PL123", max_items=2)
    assert result == [
        "https://www.youtube.com/watch?v=vid00000001",
        "https://www.youtube.com/watch?v=vid00000002",
    ]


@pytest.mark.asyncio
async def test_batch_queue_worker_completes_pipeline_and_enforces_budget_cap(
    db_engine_and_session: tuple[Any, async_sessionmaker[AsyncSession]],
    test_settings: AppSettings,
) -> None:
    _engine, session_factory = db_engine_and_session
    asr_stub = _StubMeteredASR(est_micros=200_000)
    asr_router = ASRRouter({asr_stub.id: asr_stub})
    render_worker = RenderWorker(session_factory, test_settings)
    worker = BatchQueueWorker(
        session_factory,
        test_settings,
        asr_router,
        LLMRouter(),
        render_worker,
        DaemonHub(),
        ytdlp=_StubYtDlp(),
        backoff_seconds=(0.01, 0.02, 0.03),
    )

    async with session_factory() as session:
        v1 = Video(
            source_platform="youtube",
            source_id="bqOk0000001",
            source_url="https://www.youtube.com/watch?v=bqOk0000001",
            title="Queue OK Talk",
            duration_sec=60,
            status="pending",
        )
        session.add(v1)
        q_ok = BatchQueue(
            name="Budget OK",
            source_type="url_list",
            pipeline_stages_json=["ingest", "asr", "summary"],
            status="running",
            concurrency=1,
            max_item_cost_micros=300_000,
            max_total_cost_micros=500_000,
        )
        session.add(q_ok)
        await session.flush()
        session.add(
            BatchQueueItem(
                queue_id=q_ok.id,
                source_url="https://www.youtube.com/watch?v=bqOk0000001",
                position=0,
                status="pending",
            )
        )
        q_cap = BatchQueue(
            name="Budget Exceeded",
            source_type="url_list",
            pipeline_stages_json=["ingest", "asr"],
            status="running",
            concurrency=1,
            max_item_cost_micros=50_000,  # Below 200_000 estimate -> must skip BEFORE ASR call
            max_total_cost_micros=500_000,
        )
        session.add(q_cap)
        await session.flush()
        session.add(
            BatchQueueItem(
                queue_id=q_cap.id,
                source_url="https://www.youtube.com/watch?v=bqCap000002",
                position=0,
                status="pending",
            )
        )
        await session.commit()
        q_ok_id = q_ok.id
        q_cap_id = q_cap.id

    await worker.run_queue(q_ok_id)
    assert asr_stub.calls == 1

    await worker.run_queue(q_cap_id)
    # Metered adapter must NOT have been called when estimate exceeded per-item cap.
    assert asr_stub.calls == 1

    async with session_factory() as session:
        ok_q = await session.get(BatchQueue, q_ok_id)
        ok_item = await session.scalar(select(BatchQueueItem).where(BatchQueueItem.queue_id == q_ok_id))
        cap_q = await session.get(BatchQueue, q_cap_id)
        cap_item = await session.scalar(select(BatchQueueItem).where(BatchQueueItem.queue_id == q_cap_id))
        summaries = list((await session.scalars(select(Summary))).all())

    assert ok_q is not None and ok_q.status == "completed"
    assert ok_item is not None and ok_item.status == "done"
    assert ok_item.actual_cost_micros == 200_000
    assert len(summaries) >= 1
    assert cap_q is not None and cap_q.status == "completed"
    assert cap_item is not None and cap_item.status == "skipped_budget"
    assert cap_item.last_error is not None and "Budget" in cap_item.last_error


@pytest.mark.asyncio
async def test_batch_queue_worker_retries_and_retry_failed_endpoint(
    db_engine_and_session: tuple[Any, async_sessionmaker[AsyncSession]],
    test_settings: AppSettings,
    authed_client: AsyncClient,
) -> None:
    _engine, session_factory = db_engine_and_session
    always_fail = _StubMeteredASR(est_micros=10_000, fail_times=10)
    worker = BatchQueueWorker(
        session_factory,
        test_settings,
        ASRRouter({always_fail.id: always_fail}),
        LLMRouter(),
        RenderWorker(session_factory, test_settings),
        DaemonHub(),
        ytdlp=_StubYtDlp(),
        backoff_seconds=(0.01, 0.01, 0.01),
        max_attempts=3,
    )

    async with session_factory() as session:
        q = BatchQueue(
            name="Retry Queue",
            source_type="url_list",
            pipeline_stages_json=["ingest", "asr"],
            status="running",
            concurrency=1,
            max_item_cost_micros=500_000,
            max_total_cost_micros=1_000_000,
        )
        session.add(q)
        await session.flush()
        session.add(
            BatchQueueItem(
                queue_id=q.id,
                source_url="https://www.youtube.com/watch?v=bqFail00001",
                position=0,
                status="pending",
            )
        )
        await session.commit()
        qid = q.id

    await worker.run_queue(qid)
    assert always_fail.calls == 3

    async with session_factory() as session:
        it = await session.scalar(select(BatchQueueItem).where(BatchQueueItem.queue_id == qid))
        assert it is not None
        assert it.status == "failed"
        assert it.attempt_count == 3

    # Also test HTTP retry-failed endpoint via authed_client
    created = await authed_client.post(
        "/api/queues",
        json={
            "name": "API Retry",
            "source_type": "url_list",
            "urls": ["https://www.youtube.com/watch?v=bqApi000001"],
        },
    )
    assert created.status_code == 201
    api_qid = created.json()["id"]
    empty_retry = await authed_client.post(f"/api/queues/{api_qid}/retry-failed")
    assert empty_retry.status_code == 409

    # Unknown preset_id must return HTTP 422 instead of a SQLite FK IntegrityError (500)
    bad_preset = await authed_client.post(
        "/api/queues",
        json={
            "name": "Bad Preset Queue",
            "source_type": "url_list",
            "preset_id": "preset_nonexistent_sample_id",
            "urls": ["https://www.youtube.com/watch?v=bqApi000002"],
        },
    )
    assert bad_preset.status_code == 422
    assert "not found" in bad_preset.json()["detail"].lower()


@pytest.mark.asyncio
async def test_batch_queue_worker_respects_pause_between_stages(
    db_engine_and_session: tuple[Any, async_sessionmaker[AsyncSession]],
    test_settings: AppSettings,
) -> None:
    _engine, session_factory = db_engine_and_session
    asr_stub = _StubMeteredASR(est_micros=10_000)
    worker = BatchQueueWorker(
        session_factory,
        test_settings,
        ASRRouter({asr_stub.id: asr_stub}),
        LLMRouter(),
        RenderWorker(session_factory, test_settings),
        DaemonHub(),
        ytdlp=_StubYtDlp(),
    )

    async with session_factory() as session:
        q = BatchQueue(
            name="Paused Queue",
            source_type="url_list",
            pipeline_stages_json=["ingest", "asr"],
            status="paused",
            concurrency=1,
        )
        session.add(q)
        await session.flush()
        session.add(
            BatchQueueItem(
                queue_id=q.id,
                source_url="https://www.youtube.com/watch?v=bqPause0001",
                position=0,
                status="pending",
            )
        )
        await session.commit()
        qid = q.id

    await worker.run_queue(qid)
    assert asr_stub.calls == 0

    async with session_factory() as session:
        it = await session.scalar(select(BatchQueueItem).where(BatchQueueItem.queue_id == qid))
        assert it is not None and it.status == "pending"


@pytest.mark.asyncio
async def test_complete_daemon_job_unlinks_artifact_on_db_commit_failure(
    authed_client: AsyncClient,
    test_settings: AppSettings,
) -> None:
    pair_tok = (await authed_client.post("/api/daemon/pair-token")).json()["token"]
    paired = (
        await authed_client.post(
            "/api/daemon/pair",
            json={"token": pair_tok, "name": "test-mac", "capabilities": ["h264_videotoolbox"]},
        )
    ).json()
    headers = {
        "X-Kural-Daemon-Id": paired["daemon_id"],
        "X-Kural-Daemon-Secret": paired["hmac_secret"],
    }
    seeded = (await authed_client.post("/api/videos/demo-seed")).json()
    rj = (
        await authed_client.post(
            f"/api/videos/{seeded[0]['id']}/render",
            json={"job_type": "car_m4a", "compute_target": "local_daemon"},
        )
    ).json()
    job_id = rj["id"]

    # Patch AsyncSession.commit to raise only on daemon completion path
    from sqlalchemy.ext.asyncio import AsyncSession as _AS

    orig_commit = _AS.commit
    should_fail = True

    async def _boom(self: _AS) -> None:
        nonlocal should_fail
        if should_fail:
            should_fail = False
            raise RuntimeError("Simulated DB commit failure")
        await orig_commit(self)

    with (
        patch.object(_AS, "commit", _boom),
        pytest.raises(RuntimeError, match="Simulated DB commit failure"),
    ):
        await authed_client.post(
            f"/api/daemon/jobs/{job_id}/complete",
            headers=headers,
            data={"status": "completed", "duration_ms": "12000"},
            files={"file": ("out.m4a", b"FAKE_M4A_BYTES", "audio/mp4")},
        )

    renders_dir = Path(test_settings.kural_media_dir) / "renders"
    leftover = list(renders_dir.glob(f"{job_id}-*.m4a")) if renders_dir.exists() else []
    assert leftover == []
    # Keep unused import clean
    assert RenderJob.__tablename__ == "render_jobs"


@pytest.mark.asyncio
async def test_recover_on_startup_resets_paused_queue_items_and_summary_requires_transcript(
    db_engine_and_session: tuple[Any, async_sessionmaker[AsyncSession]],
    test_settings: AppSettings,
) -> None:
    _engine, session_factory = db_engine_and_session
    worker = BatchQueueWorker(
        session_factory,
        test_settings,
        ASRRouter(),
        LLMRouter(),
        RenderWorker(session_factory, test_settings),
        DaemonHub(),
        ytdlp=_StubYtDlp(),
        backoff_seconds=(0.01, 0.01, 0.01),
        max_attempts=1,
    )
    async with session_factory() as session:
        pq = BatchQueue(
            name="Paused Orphan",
            source_type="url_list",
            pipeline_stages_json=["ingest"],
            status="paused",
            concurrency=1,
        )
        sq = BatchQueue(
            name="Summary Without Transcript",
            source_type="url_list",
            pipeline_stages_json=["ingest", "summary"],
            status="running",
            concurrency=1,
        )
        session.add_all([pq, sq])
        await session.flush()
        session.add(
            BatchQueueItem(
                queue_id=pq.id,
                source_url="https://www.youtube.com/watch?v=orphPaused1",
                position=0,
                status="running",
            )
        )
        session.add(
            BatchQueueItem(
                queue_id=sq.id,
                source_url="https://www.youtube.com/watch?v=noTrnSum001",
                position=0,
                status="pending",
            )
        )
        await session.commit()
        pq_id, sq_id = pq.id, sq.id

    await worker.recover_on_startup()
    # Allow notified running queue task to settle cleanly
    await worker.shutdown()
    await worker.run_queue(sq_id)

    async with session_factory() as session:
        paused_item = await session.scalar(
            select(BatchQueueItem).where(BatchQueueItem.queue_id == pq_id)
        )
        sum_item = await session.scalar(
            select(BatchQueueItem).where(BatchQueueItem.queue_id == sq_id)
        )
        assert paused_item is not None and paused_item.status == "pending"
        assert sum_item is not None and sum_item.status == "failed"
