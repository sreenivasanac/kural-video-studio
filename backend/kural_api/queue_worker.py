"""Background batch queue worker with exponential backoff and hard budget enforcement."""

from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kural_api.render_worker import RenderWorker, decide_compute_routing
from kural_api.routers.daemon import DaemonHub
from kural_api.routers.videos import (
    _extractive_fallback_summary,
    _load_active_transcript,
    _match_channel_preset,
    _segment_to_contract,
    resolve_video_effective_config,
)
from kural_core.asr import ASROptions, ASRRouter
from kural_core.budget import BudgetExceededError, BudgetGuard
from kural_core.config import AppSettings
from kural_core.contracts import MediaRef, TranscriptContract
from kural_core.ingestion import YtDlpWrapper, parse_source_url
from kural_core.llm import (
    LLMRouter,
    estimate_token_count,
    format_segments_for_prompt,
    summarize_transcript,
)
from kural_core.models import (
    BatchQueue,
    BatchQueueItem,
    KeytermPack,
    PromptTemplate,
    RenderJob,
    Summary,
    Transcript,
    TranscriptSegment,
    Video,
)

BACKOFF_SECONDS: tuple[float, ...] = (15.0, 45.0, 180.0)
MAX_ATTEMPTS = 3
_METERED_LLM_PROVIDERS = frozenset(
    {"openai_byok", "anthropic_byok", "gemini_byok", "openrouter_byok"}
)
_LLM_MICROS_PER_1K_INPUT: dict[str, int] = {
    "openai_byok": 500,
    "anthropic_byok": 3_000,
    "gemini_byok": 200,
    "openrouter_byok": 600,
}


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


class BatchQueueWorker:
    """Processes playlist/channel/URL-list batch queues with bounded concurrency and hard caps."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: AppSettings,
        asr_router: ASRRouter,
        llm_router: LLMRouter,
        render_worker: RenderWorker,
        daemon_hub: DaemonHub | None = None,
        *,
        ytdlp: YtDlpWrapper | None = None,
        backoff_seconds: tuple[float, ...] = BACKOFF_SECONDS,
        max_attempts: int = MAX_ATTEMPTS,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._asr_router = asr_router
        self._llm_router = llm_router
        self._render_worker = render_worker
        self._daemon_hub = daemon_hub
        self._ytdlp = ytdlp or YtDlpWrapper()
        self._backoff_seconds = backoff_seconds
        self._max_attempts = max(1, max_attempts)
        self._guard = BudgetGuard()
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._budget_locks: dict[str, asyncio.Lock] = {}

    def _budget_lock(self, queue_id: str) -> asyncio.Lock:
        lock = self._budget_locks.get(queue_id)
        if lock is None:
            lock = asyncio.Lock()
            self._budget_locks[queue_id] = lock
        return lock

    def notify(self, queue_id: str) -> None:
        """Schedule processing for ``queue_id`` if not already active."""
        existing = self._tasks.get(queue_id)
        if existing is not None and not existing.done():
            return
        task = asyncio.create_task(self.run_queue(queue_id), name=f"kural-queue-{queue_id}")
        self._tasks[queue_id] = task
        task.add_done_callback(lambda _t, qid=queue_id: self._tasks.pop(qid, None))

    def cancel(self, queue_id: str) -> bool:
        """Cancel the running task for ``queue_id`` if present."""
        task = self._tasks.pop(queue_id, None)
        if task is not None and not task.done():
            task.cancel()
            return True
        return False

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        self._tasks.clear()
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    async def recover_on_startup(self) -> None:
        """Reset orphaned ``running`` items on ``running`` queues and resume processing."""
        async with self._session_factory() as session:
            running_queues = list(
                (await session.scalars(select(BatchQueue).where(BatchQueue.status == "running"))).all()
            )
            queue_ids = [q.id for q in running_queues]
            if queue_ids:
                await session.execute(
                    update(BatchQueueItem)
                    .where(
                        BatchQueueItem.queue_id.in_(queue_ids),
                        BatchQueueItem.status == "running",
                    )
                    .values(status="pending", next_retry_at=None)
                    .execution_options(synchronize_session=False)
                )
                await session.commit()
        for qid in queue_ids:
            self.notify(qid)

    async def _queue_status(self, queue_id: str) -> str | None:
        async with self._session_factory() as session:
            row = await session.get(BatchQueue, queue_id)
            return row.status if row is not None else None

    async def run_queue(self, queue_id: str) -> None:
        """Run a batch queue until completed, paused, cancelled, or drained."""
        try:
            while True:
                now = datetime.now(UTC)
                async with self._session_factory() as session:
                    queue = await session.get(BatchQueue, queue_id)
                    if queue is None or queue.status != "running":
                        return
                    concurrency = min(max(1, int(queue.concurrency or 1)), 4)
                    items = list(
                        (
                            await session.scalars(
                                select(BatchQueueItem)
                                .where(BatchQueueItem.queue_id == queue_id)
                                .order_by(BatchQueueItem.position.asc())
                            )
                        ).all()
                    )

                pending_items = [it for it in items if it.status == "pending"]
                running_items = [it for it in items if it.status == "running"]
                if not pending_items and not running_items:
                    async with self._session_factory() as session:
                        q_row = await session.get(BatchQueue, queue_id)
                        if q_row is not None and q_row.status == "running":
                            q_row.status = "completed"
                            await session.commit()
                    return

                ready_ids: list[str] = []
                next_wake: float | None = None
                for it in pending_items:
                    retry_at = _ensure_utc(it.next_retry_at)
                    if retry_at is None or retry_at <= now:
                        ready_ids.append(it.id)
                    else:
                        delay = max(0.05, (retry_at - now).total_seconds())
                        next_wake = delay if next_wake is None else min(next_wake, delay)

                if not ready_ids:
                    if next_wake is not None:
                        await asyncio.sleep(min(next_wake, 1.0))
                        continue
                    await asyncio.sleep(0.2)
                    continue

                sem = asyncio.Semaphore(concurrency)

                async def _bounded(item_id: str, _sem: asyncio.Semaphore = sem) -> None:
                    async with _sem:
                        await self._process_item(queue_id, item_id)

                batch = ready_ids[:concurrency]
                await asyncio.gather(*(_bounded(iid) for iid in batch))
        except asyncio.CancelledError:
            raise

    async def _abort_if_inactive(self, queue_id: str, item_id: str) -> bool:
        q_status = await self._queue_status(queue_id)
        if q_status == "running":
            return False
        next_item_status = "cancelled" if q_status == "cancelled" else "pending"
        async with self._session_factory() as session:
            await session.execute(
                update(BatchQueueItem)
                .where(BatchQueueItem.id == item_id, BatchQueueItem.status == "running")
                .values(status=next_item_status)
                .execution_options(synchronize_session=False)
            )
            await session.commit()
        return True

    async def _mark_item_budget_skip(
        self,
        item_id: str,
        *,
        estimated_cost_micros: int,
        reason: str,
    ) -> None:
        async with self._session_factory() as session:
            it = await session.get(BatchQueueItem, item_id)
            if it is None or it.status == "cancelled":
                return
            it.status = "skipped_budget"
            it.estimated_cost_micros = max(it.estimated_cost_micros, estimated_cost_micros)
            it.last_error = reason[:500]
            it.next_retry_at = None
            await session.commit()

    async def _record_item_failure(self, item_id: str, error: Exception) -> None:
        async with self._session_factory() as session:
            it = await session.get(BatchQueueItem, item_id)
            if it is None or it.status in {"cancelled", "skipped_budget", "done"}:
                return
            it.attempt_count += 1
            it.last_error = str(error)[:500]
            if it.attempt_count >= self._max_attempts:
                it.status = "failed"
                it.next_retry_at = None
            else:
                idx = min(it.attempt_count - 1, len(self._backoff_seconds) - 1)
                it.status = "pending"
                it.next_retry_at = datetime.now(UTC) + timedelta(seconds=self._backoff_seconds[idx])
            await session.commit()

    async def _process_item(self, queue_id: str, item_id: str) -> None:
        # Atomically claim item only while queue is still running.
        async with self._session_factory() as session:
            queue = await session.get(BatchQueue, queue_id)
            if queue is None or queue.status != "running":
                return
            upd = await session.execute(
                update(BatchQueueItem)
                .where(BatchQueueItem.id == item_id, BatchQueueItem.status == "pending")
                .values(status="running")
                .execution_options(synchronize_session=False)
            )
            if upd.rowcount != 1:
                await session.rollback()
                return
            item = await session.get(BatchQueueItem, item_id)
            if item is None:
                await session.rollback()
                return
            source_url = item.source_url
            stages = list(queue.pipeline_stages_json or ["ingest"])
            preset_id = queue.preset_id
            max_item_micros = int(queue.max_item_cost_micros)
            max_total_micros = int(queue.max_total_cost_micros)
            existing_video_id = item.video_id
            await session.commit()

        try:
            video_id = existing_video_id

            # Stage 1: Ingest (always required when video_id is missing)
            if "ingest" in stages or not video_id:
                if await self._abort_if_inactive(queue_id, item_id):
                    return
                video_id = await self._stage_ingest(source_url, preset_id)
                async with self._session_factory() as session:
                    it = await session.get(BatchQueueItem, item_id)
                    if it is not None:
                        it.video_id = video_id
                        await session.commit()

            # Stage 2: ASR (captions-first, budget-gated before any metered call)
            if "asr" in stages and video_id:
                if await self._abort_if_inactive(queue_id, item_id):
                    return
                skipped = await self._stage_asr(
                    queue_id=queue_id,
                    item_id=item_id,
                    video_id=video_id,
                    max_item_micros=max_item_micros,
                    max_total_micros=max_total_micros,
                )
                if skipped:
                    return

            # Stage 3: Summary (LLM or free extractive fallback)
            if "summary" in stages and video_id:
                if await self._abort_if_inactive(queue_id, item_id):
                    return
                skipped = await self._stage_summary(
                    queue_id=queue_id,
                    item_id=item_id,
                    video_id=video_id,
                    max_item_micros=max_item_micros,
                    max_total_micros=max_total_micros,
                )
                if skipped:
                    return

            # Stage 4: Car M4A render job (routed safely to daemon or CPU fallback)
            if "car_m4a" in stages and video_id:
                if await self._abort_if_inactive(queue_id, item_id):
                    return
                await self._stage_car_m4a(video_id)

            async with self._session_factory() as session:
                it = await session.get(BatchQueueItem, item_id)
                if it is not None and it.status == "running":
                    it.status = "done"
                    it.next_retry_at = None
                    it.last_error = None
                    await session.commit()
        except asyncio.CancelledError:
            with contextlib.suppress(Exception):
                await asyncio.shield(self._abort_if_inactive(queue_id, item_id))
            raise
        except Exception as exc:  # noqa: BLE001
            await self._record_item_failure(item_id, exc)

    async def _stage_ingest(self, source_url: str, preset_id: str | None) -> str:
        parsed = parse_source_url(source_url)
        async with self._session_factory() as session:
            existing = await session.scalar(
                select(Video).where(
                    Video.source_platform == parsed.platform,
                    Video.source_id == parsed.source_id,
                )
            )
            if existing is not None:
                if existing.matched_preset_id is None and preset_id:
                    existing.matched_preset_id = preset_id
                    await session.commit()
                return existing.id

            title = f"{parsed.platform.upper()} {parsed.source_id}"
            duration_sec: int | None = None
            channel_id: str | None = None
            channel_name = parsed.handle
            if self._ytdlp.is_available():
                try:
                    meta = await self._ytdlp.fetch_metadata(parsed.canonical_url)
                    if meta.get("title"):
                        title = str(meta["title"])
                    if meta.get("duration") is not None:
                        duration_sec = max(0, int(meta["duration"]))
                    if meta.get("channel_id"):
                        channel_id = str(meta["channel_id"])
                    if meta.get("uploader") or meta.get("channel"):
                        channel_name = str(meta.get("channel") or meta.get("uploader"))
                except Exception:  # noqa: BLE001
                    pass

            matched_preset_id = preset_id
            if not matched_preset_id:
                preset = await _match_channel_preset(
                    session,
                    channel_id=channel_id,
                    channel_name=channel_name,
                    handle=parsed.handle,
                    title=title,
                )
                matched_preset_id = preset.id if preset is not None else None

            video = Video(
                source_platform=parsed.platform,
                source_id=parsed.source_id,
                source_url=parsed.canonical_url,
                title=title,
                channel_id=channel_id,
                channel_name=channel_name,
                duration_sec=duration_sec,
                matched_preset_id=matched_preset_id,
                overrides_json={},
                status="pending",
            )
            session.add(video)
            await session.commit()
            await session.refresh(video)
            return video.id

    async def _stage_asr(
        self,
        *,
        queue_id: str,
        item_id: str,
        video_id: str,
        max_item_micros: int,
        max_total_micros: int,
    ) -> bool:
        """Run ASR stage; returns True if the item was marked ``skipped_budget``."""
        async with self._session_factory() as session:
            video = await session.get(Video, video_id)
            if video is None:
                raise RuntimeError(f"Video '{video_id}' missing for ASR stage.")
            active_trn = await session.scalar(
                select(Transcript.id).where(
                    Transcript.video_id == video_id,
                    Transcript.is_active.is_(True),
                )
            )
            if active_trn is not None:
                return False

            eff = await resolve_video_effective_config(session, video)
            provider_chain = list(eff.asr_provider_chain or ["captions", "sarvam:saaras:v4"])
            keyterms = list(eff.extra_keyterms)
            if eff.keyterm_pack_id:
                pack = await session.get(KeytermPack, eff.keyterm_pack_id)
                if pack is not None:
                    keyterms.extend(
                        str(t.get("term", "")) for t in (pack.terms_json or []) if t.get("term")
                    )
            cache = dict(video.media_cache_json or {})
            audio_ref = MediaRef(
                video_id=video.id,
                local_path=cache.get("local_path"),
                remote_url=video.source_url,
                duration_sec=video.duration_sec or 0,
                byte_size=cache.get("byte_size"),
                sha256=cache.get("sha256"),
                cache_host=cache.get("cache_host", "server"),
            )
            pack_id = eff.keyterm_pack_id
            source_url = video.source_url
            asr_mode = eff.asr_mode

        opts = ASROptions(mode=asr_mode, language_code="unknown", keyterms=keyterms)
        audio_ready = bool(audio_ref.local_path and Path(audio_ref.local_path).exists())
        draft = None
        ledger_id: str | None = None
        last_errors: list[str] = []

        for pid in provider_chain:
            adapter = self._asr_router.get(pid)
            if adapter is None or not adapter.is_available():
                continue

            if pid == "captions":
                if not opts.raw_captions and self._ytdlp.is_available():
                    try:
                        sub_res = await self._ytdlp.fetch_subtitles(
                            source_url, video_id, self._settings.media_path / "subs"
                        )
                        if sub_res is not None:
                            sub_fmt, sub_text = sub_res
                            opts.captions_format = "json3" if sub_fmt == "json3" else "vtt"
                            opts.raw_captions = sub_text
                    except Exception as exc:  # noqa: BLE001
                        last_errors.append(f"captions: {exc}")
                if not opts.raw_captions:
                    continue
            elif not audio_ready and self._ytdlp.is_available():
                try:
                    audio_ref = await self._ytdlp.download_audio(
                        source_url, video_id, self._settings.media_path / "audio"
                    )
                    audio_ready = True
                    async with self._session_factory() as session:
                        v = await session.get(Video, video_id)
                        if v is not None:
                            mc = dict(v.media_cache_json or {})
                            mc.update(
                                {
                                    "local_path": audio_ref.local_path,
                                    "byte_size": audio_ref.byte_size,
                                    "sha256": audio_ref.sha256,
                                }
                            )
                            v.media_cache_json = mc
                            if audio_ref.duration_sec and not v.duration_sec:
                                v.duration_sec = audio_ref.duration_sec
                            await session.commit()
                except Exception as exc:  # noqa: BLE001
                    last_errors.append(f"{pid}: {exc}")
                    continue

            est_micros = adapter.estimate_cost_micros(audio_ref.duration_sec or 60, opts)
            attempt_ledger_id: str | None = None
            if est_micros > 0:
                async with self._budget_lock(queue_id), self._session_factory() as session:
                    try:
                        res = await self._guard.check_and_reserve(
                            session,
                            category="asr",
                            provider=pid,
                            units_estimated=float(audio_ref.duration_sec or 0),
                            unit_type="audio_sec",
                            estimated_cost_micros=est_micros,
                            budget_config=eff.compute_budget,
                            video_id=video_id,
                            batch_queue_id=queue_id,
                            max_item_cost_micros=max_item_micros,
                            max_queue_cost_micros=max_total_micros,
                        )
                        await session.commit()
                        attempt_ledger_id = res.ledger_id
                    except BudgetExceededError as exc:
                        await session.rollback()
                        await self._mark_item_budget_skip(
                            item_id,
                            estimated_cost_micros=est_micros,
                            reason=str(exc),
                        )
                        return True

            try:
                draft = await adapter.transcribe(audio_ref, opts)
                ledger_id = attempt_ledger_id
                break
            except Exception as exc:  # noqa: BLE001
                if attempt_ledger_id is not None:
                    async with self._budget_lock(queue_id), self._session_factory() as session:
                        await self._guard.release_reservation(session, attempt_ledger_id)
                        await session.commit()
                last_errors.append(f"{pid}: {exc}")

        if draft is None:
            raise RuntimeError(
                "No ASR provider succeeded for batch item: "
                + ("; ".join(last_errors) if last_errors else "none available")
            )

        if ledger_id is not None:
            async with self._budget_lock(queue_id), self._session_factory() as session:
                await self._guard.reconcile_actual(
                    session,
                    ledger_id,
                    actual_cost_micros=draft.cost_usd_micros,
                    units_consumed=float(audio_ref.duration_sec or 0),
                )
                it = await session.get(BatchQueueItem, item_id)
                if it is not None:
                    it.estimated_cost_micros = max(it.estimated_cost_micros, draft.cost_usd_micros)
                    it.actual_cost_micros += draft.cost_usd_micros
                await session.commit()

        async with self._session_factory() as session:
            await session.execute(
                update(Transcript)
                .where(Transcript.video_id == video_id, Transcript.is_active.is_(True))
                .values(is_active=False)
                .execution_options(synchronize_session=False)
            )
            trn = Transcript(
                video_id=video_id,
                provider=draft.provider,
                mode=draft.mode,
                language_code=draft.language_code,
                keyterm_pack_id=pack_id,
                timestamp_granularity=draft.timestamp_granularity,
                diarized=draft.diarized,
                is_active=True,
                cost_usd_micros=draft.cost_usd_micros,
                metadata_json=draft.metadata,
            )
            session.add(trn)
            await session.flush()
            for seg in draft.segments:
                session.add(
                    TranscriptSegment(
                        transcript_id=trn.id,
                        seq=seg.seq,
                        start_ms=seg.start_ms,
                        end_ms=seg.end_ms,
                        speaker=seg.speaker,
                        text_codemix=seg.text_codemix,
                        text_native=seg.text_native,
                        text_translit=seg.text_translit,
                        text_english=seg.text_english,
                        words_json=[w.model_dump() for w in seg.words] if seg.words else None,
                        avg_confidence=seg.avg_confidence,
                    )
                )
            v = await session.get(Video, video_id)
            if v is not None:
                v.status = "ready"
                if not v.duration_sec and draft.segments:
                    v.duration_sec = max(1, draft.segments[-1].end_ms // 1000)
            await session.commit()

        return False

    async def _stage_summary(
        self,
        *,
        queue_id: str,
        item_id: str,
        video_id: str,
        max_item_micros: int,
        max_total_micros: int,
    ) -> bool:
        async with self._session_factory() as session:
            video = await session.get(Video, video_id)
            if video is None:
                return False
            existing_sum = await session.scalar(
                select(Summary.id).where(Summary.video_id == video_id)
            )
            if existing_sum is not None:
                return False
            try:
                trn, segs = await _load_active_transcript(session, video_id)
            except Exception:  # noqa: BLE001
                return False
            eff = await resolve_video_effective_config(session, video)
            tpl = await session.get(PromptTemplate, eff.prompt_template_id)
            if tpl is None:
                tpl = await session.scalar(
                    select(PromptTemplate).where(
                        PromptTemplate.kind == "summary",
                        PromptTemplate.is_default.is_(True),
                    )
                )
            contract_segs = [_segment_to_contract(s) for s in segs]
            transcript_contract = TranscriptContract(
                id=trn.id,
                video_id=video_id,
                provider=trn.provider,
                mode=trn.mode,  # type: ignore[arg-type]
                language_code=trn.language_code,
                timestamp_granularity=trn.timestamp_granularity,  # type: ignore[arg-type]
                diarized=trn.diarized,
                segments=contract_segs,
            )
            title = video.title
            duration_sec = video.duration_sec or 0
            keyterms = list(eff.extra_keyterms)
            provider_chain = list(eff.llm_provider_chain)
            tpl_id = tpl.id if tpl is not None else None
            tpl_name = tpl.name if tpl is not None else "default"
            system_prompt = tpl.system_prompt if tpl is not None else "Summarize this transcript."
            user_template = tpl.user_prompt_template if tpl is not None else "{{transcript}}"
            budget_cfg = eff.compute_budget
            item_row = await session.get(BatchQueueItem, item_id)
            item_actual_micros = int(item_row.actual_cost_micros) if item_row is not None else 0

        # Check BudgetGuard before invoking any metered BYOK LLM provider.
        llm_ledger_id: str | None = None
        first_avail = next(
            (
                pid
                for pid in provider_chain
                if (prov := self._llm_router.get(pid)) is not None and prov.is_available()
            ),
            None,
        )
        if first_avail in _METERED_LLM_PROVIDERS:
            est_in_tokens = estimate_token_count(format_segments_for_prompt(contract_segs)) + 500
            rate_per_1k = _LLM_MICROS_PER_1K_INPUT.get(first_avail, 1_000)
            est_llm_micros = max(1, (est_in_tokens * rate_per_1k + 999) // 1000 + 2_000)
            remaining_item_micros = max(0, max_item_micros - item_actual_micros)
            async with self._budget_lock(queue_id), self._session_factory() as session:
                try:
                    res = await self._guard.check_and_reserve(
                        session,
                        category="llm",
                        provider=first_avail,
                        units_estimated=float(est_in_tokens),
                        unit_type="tokens",
                        estimated_cost_micros=est_llm_micros,
                        budget_config=budget_cfg,
                        video_id=video_id,
                        batch_queue_id=queue_id,
                        max_item_cost_micros=remaining_item_micros,
                        max_queue_cost_micros=max_total_micros,
                    )
                    await session.commit()
                    llm_ledger_id = res.ledger_id
                except BudgetExceededError as exc:
                    await session.rollback()
                    await self._mark_item_budget_skip(
                        item_id,
                        estimated_cost_micros=est_llm_micros,
                        reason=str(exc),
                    )
                    return True

        try:
            resp = await summarize_transcript(
                self._llm_router,
                title=title,
                duration_sec=duration_sec,
                transcript=transcript_contract,
                system_prompt=system_prompt,
                user_prompt_template=user_template,
                keyterms=keyterms,
                provider_chain=provider_chain,
            )
            content_md = resp.content
            structured: dict[str, Any] = resp.metadata
            llm_provider = resp.provider
            llm_model = resp.model
            in_tok, out_tok = resp.input_tokens, resp.output_tokens
            cost_micros, latency_ms = resp.cost_usd_micros, resp.latency_ms
            if llm_ledger_id is not None:
                async with self._budget_lock(queue_id), self._session_factory() as session:
                    await self._guard.reconcile_actual(
                        session,
                        llm_ledger_id,
                        actual_cost_micros=cost_micros,
                        units_consumed=float(in_tok + out_tok),
                    )
                    it = await session.get(BatchQueueItem, item_id)
                    if it is not None:
                        it.estimated_cost_micros = max(it.estimated_cost_micros, cost_micros)
                        it.actual_cost_micros += cost_micros
                    await session.commit()
        except Exception:  # noqa: BLE001
            if llm_ledger_id is not None:
                async with self._budget_lock(queue_id), self._session_factory() as session:
                    await self._guard.release_reservation(session, llm_ledger_id)
                    await session.commit()
            content_md, structured = _extractive_fallback_summary(title, contract_segs, tpl_name)
            llm_provider = provider_chain[0] if provider_chain else "local"
            llm_model = "local-extractive-fallback"
            in_tok, out_tok, cost_micros, latency_ms = 0, 0, 0, 5

        async with self._session_factory() as session:
            session.add(
                Summary(
                    video_id=video_id,
                    transcript_id=trn.id,
                    prompt_template_id=tpl_id,
                    llm_provider=llm_provider,
                    llm_model=llm_model,
                    content_md=content_md,
                    structured_json=structured,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    cost_usd_micros=cost_micros,
                    latency_ms=latency_ms,
                )
            )
            await session.commit()
        return False

    async def _stage_car_m4a(self, video_id: str) -> None:
        daemon_online = bool(self._daemon_hub is not None and self._daemon_hub.is_online())
        effective_target, initial_status = decide_compute_routing(
            "car_m4a", "local_daemon", daemon_online
        )
        async with self._session_factory() as session:
            video = await session.get(Video, video_id)
            if video is None:
                return
            eff = await resolve_video_effective_config(session, video)
            active_trn_id = await session.scalar(
                select(Transcript.id)
                .where(Transcript.video_id == video_id, Transcript.is_active.is_(True))
                .order_by(Transcript.created_at.desc())
            )
            job = RenderJob(
                video_id=video_id,
                transcript_id=active_trn_id,
                job_type="car_m4a",
                compute_target=effective_target,
                params_json={"pacing": eff.pacing.model_dump()},
                status=initial_status,
                progress_pct=0,
                in_rss_feed=True,
            )
            session.add(job)
            await session.commit()
            job_id = job.id

        if effective_target == "hetzner_cpu" and initial_status == "queued":
            self._render_worker.enqueue(job_id)
        elif daemon_online and self._daemon_hub is not None:
            await self._daemon_hub.broadcast({"type": "job_available", "job_ids": [job_id]})
