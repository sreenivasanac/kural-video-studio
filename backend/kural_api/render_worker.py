"""Async render job routing and execution worker (Car M4A & paced MP4).

Hard rule (DESIGN_PLAN §8):
- Never run 1080p ``pace_mp4`` renders on the shared CX33 CPU box when the Mac daemon
  is offline. Queue them as ``waiting_daemon`` until the daemon reconnects.
- CPU-only ``car_m4a`` / ``rss_publish`` fallback runs with single concurrency
  (``asyncio.Semaphore(1)``).
"""

from __future__ import annotations

import asyncio
import contextlib
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from kural_core.config import AppSettings
from kural_core.contracts import PacingConfig
from kural_core.ingestion import YtDlpWrapper
from kural_core.models import RenderJob, Summary, Video
from kural_pacing import (
    ChapterMarker,
    build_edl_from_intervals,
    detect_speech_intervals,
    extract_pcm_wav_16k,
    render_car_m4a,
    render_paced_mp4,
    slice_and_rebase_edl,
)


def decide_compute_routing(
    job_type: str,
    requested_target: str,
    daemon_online: bool,
) -> tuple[str, str]:
    """Return ``(effective_compute_target, initial_status)`` for a new render job."""
    if job_type == "pace_mp4":
        if not daemon_online:
            return "local_daemon", "waiting_daemon"
        return "local_daemon", "queued"

    if requested_target == "local_daemon" and not daemon_online:
        return "hetzner_cpu", "queued"
    return requested_target, "queued"


async def _load_chapters(session: AsyncSession, video_id: str) -> list[ChapterMarker]:
    summary = await session.scalar(
        select(Summary)
        .where(Summary.video_id == video_id)
        .order_by(Summary.created_at.desc())
    )
    if summary is None or not isinstance(summary.structured_json, dict):
        return []
    raw = summary.structured_json.get("chapters") or []
    chapters: list[ChapterMarker] = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        start_ms = int(item.get("start_ms", 0))
        end_ms_raw = item.get("end_ms")
        chapters.append(
            ChapterMarker(
                title=str(item["title"]),
                start_ms=max(0, start_ms),
                end_ms=int(end_ms_raw) if end_ms_raw is not None else None,
            )
        )
    return chapters


class RenderWorker:
    """In-process async worker that renders Car M4A and paced MP4 jobs safely."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: AppSettings,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._cpu_sem = asyncio.Semaphore(1)
        self._tasks: dict[str, asyncio.Task[None]] = {}

    def enqueue(self, job_id: str) -> None:
        existing = self._tasks.get(job_id)
        if existing is not None and not existing.done():
            return
        task = asyncio.create_task(self.execute_job(job_id), name=f"kural-render-{job_id}")
        self._tasks[job_id] = task
        task.add_done_callback(lambda _t, jid=job_id: self._tasks.pop(jid, None))

    def cancel(self, job_id: str) -> bool:
        task = self._tasks.pop(job_id, None)
        if task is not None and not task.done():
            task.cancel()
            return True
        return False

    async def shutdown(self) -> None:
        tasks = list(self._tasks.values())
        self._tasks.clear()
        for t in tasks:
            t.cancel()
        for t in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t

    async def _update_job(self, job_id: str, **fields: Any) -> bool:
        async with self._session_factory() as session:
            job = await session.get(RenderJob, job_id)
            if job is None or job.status == "cancelled":
                return False
            for k, v in fields.items():
                setattr(job, k, v)
            await session.commit()
            return True

    async def recover_on_startup(self) -> None:
        """Recover orphaned ``hetzner_cpu`` render jobs left behind by a previous process."""
        async with self._session_factory() as session:
            running = list(
                (
                    await session.scalars(
                        select(RenderJob).where(
                            RenderJob.status == "running",
                            RenderJob.compute_target == "hetzner_cpu",
                        )
                    )
                ).all()
            )
            for job in running:
                job.status = "failed"
                job.error_message = "Interrupted by server restart."
                job.completed_at = datetime.now(UTC)

            queued = list(
                (
                    await session.scalars(
                        select(RenderJob).where(
                            RenderJob.status == "queued",
                            RenderJob.compute_target == "hetzner_cpu",
                        )
                    )
                ).all()
            )
            to_enqueue: list[str] = []
            for job in queued:
                video = await session.get(Video, job.video_id)
                cache = (video.media_cache_json or {}) if video is not None else {}
                local_path = cache.get("local_path")
                has_cached = bool(local_path and Path(str(local_path)).exists())
                if has_cached or self._settings.kural_auto_render_download:
                    to_enqueue.append(job.id)
            if running:
                await session.commit()
        for jid in to_enqueue:
            self.enqueue(jid)

    async def execute_job(self, job_id: str) -> None:
        try:
            async with self._cpu_sem:
                async with self._session_factory() as session:
                    job = await session.get(RenderJob, job_id)
                    if job is None or job.status in {"cancelled", "completed", "waiting_daemon"}:
                        return
                    # Hard architectural guard: never run local_daemon jobs on the API server process.
                    if job.compute_target == "local_daemon":
                        return
                    video = await session.get(Video, job.video_id)
                    if video is None:
                        job.status = "failed"
                        job.error_message = "Associated video not found."
                        job.completed_at = datetime.now(UTC)
                        await session.commit()
                        return
                    job_type = job.job_type
                    params = dict(job.params_json or {})
                    cache = dict(video.media_cache_json or {})
                    source_url = video.source_url
                    video_id = video.id
                    video_title = video.title
                    chapters = await _load_chapters(session, video_id)
                    job.status = "running"
                    job.progress_pct = 10
                    await session.commit()

                # Resolve source media path (cached or fetched via yt-dlp)
                local_path_str = (
                    cache.get("video_local_path")
                    if job_type == "pace_mp4"
                    else cache.get("local_path")
                )
                src_path = Path(local_path_str) if local_path_str else None
                if src_path is None or not src_path.exists():
                    ytdlp = YtDlpWrapper(cookies_file=self._settings.kural_ytdlp_cookies_file)
                    if not ytdlp.is_available():
                        raise RuntimeError("No cached media file and yt-dlp is unavailable.")
                    out_dir = self._settings.media_path / "audio"
                    media_ref = (
                        await ytdlp.download_video(source_url, video_id, out_dir)
                        if job_type == "pace_mp4"
                        else await ytdlp.download_audio(source_url, video_id, out_dir)
                    )
                    src_path = Path(media_ref.local_path or "")
                    async with self._session_factory() as session:
                        v = await session.get(Video, video_id)
                        if v is not None:
                            mc = dict(v.media_cache_json or {})
                            key = "video_local_path" if job_type == "pace_mp4" else "local_path"
                            mc[key] = str(src_path)
                            mc["byte_size"] = media_ref.byte_size
                            mc["sha256"] = media_ref.sha256
                            v.media_cache_json = mc
                            if media_ref.duration_sec and not v.duration_sec:
                                v.duration_sec = media_ref.duration_sec
                            await session.commit()

                if not await self._update_job(job_id, progress_pct=30):
                    return

                pacing_cfg = PacingConfig.model_validate(params.get("pacing") or {})
                with tempfile.TemporaryDirectory(prefix="kural_vad_") as tmpdir:
                    pcm_wav = await extract_pcm_wav_16k(src_path, Path(tmpdir) / "pcm16.wav")
                    intervals, total_ms, _vad_engine = await asyncio.to_thread(
                        detect_speech_intervals,
                        pcm_wav,
                        threshold=pacing_cfg.vad_threshold,
                    )

                if not await self._update_job(job_id, progress_pct=55):
                    return

                edl = build_edl_from_intervals(intervals, total_ms, pacing_cfg)
                ch_start = params.get("chapter_range_start_ms")
                ch_end = params.get("chapter_range_end_ms")
                if ch_start is not None or ch_end is not None:
                    # Keep orig_start_ms/orig_end_ms in absolute source coordinates so FFmpeg
                    # trims, chapter markers, and time_map all share one coordinate frame.
                    edl = slice_and_rebase_edl(edl, ch_start, ch_end, rebase_orig=False)
                    if not edl:
                        raise RuntimeError("Selected chapter range produced an empty EDL.")
                    lo_ms = max(0, int(ch_start)) if ch_start is not None else edl[0].orig_start_ms
                    hi_ms = int(ch_end) if ch_end is not None else edl[-1].orig_end_ms
                    chapters = [
                        ChapterMarker(
                            title=ch.title,
                            start_ms=max(lo_ms, ch.start_ms),
                            end_ms=min(hi_ms, ch.end_ms) if ch.end_ms is not None else hi_ms,
                        )
                        for ch in chapters
                        if (ch.end_ms is None or ch.end_ms > lo_ms) and ch.start_ms < hi_ms
                    ]

                renders_dir = self._settings.media_path / "renders"
                renders_dir.mkdir(parents=True, exist_ok=True)
                ext = "mp4" if job_type == "pace_mp4" else "m4a"
                rel_out = f"renders/{job_id}.{ext}"
                abs_out = self._settings.media_path / rel_out

                if job_type == "pace_mp4":
                    res = await render_paced_mp4(
                        src_path,
                        abs_out,
                        edl,
                        chapters=chapters or None,
                        title=video_title,
                    )
                else:
                    res = await render_car_m4a(
                        src_path,
                        abs_out,
                        edl,
                        chapters=chapters or None,
                        title=video_title,
                    )

                # Re-check cancellation before marking completed
                async with self._session_factory() as session:
                    job = await session.get(RenderJob, job_id)
                    if job is None or job.status == "cancelled":
                        with contextlib.suppress(OSError):
                            abs_out.unlink(missing_ok=True)
                        return
                    job.status = "completed"
                    job.progress_pct = 100
                    job.output_path = rel_out
                    job.output_duration_sec = max(1, int(round(res.duration_ms / 1000.0)))
                    job.output_bytes = res.byte_size
                    job.time_map_json = res.time_map
                    job.completed_at = datetime.now(UTC)
                    merged_params = dict(job.params_json or {})
                    merged_params["encoder_used"] = res.encoder_used
                    if res.lufs_integrated is not None:
                        merged_params["lufs_integrated"] = res.lufs_integrated
                    job.params_json = merged_params
                    await session.commit()
        except asyncio.CancelledError:
            with contextlib.suppress(Exception):
                await asyncio.shield(
                    self._update_job(
                        job_id,
                        status="cancelled",
                        completed_at=datetime.now(UTC),
                    )
                )
            raise
        except Exception as exc:  # noqa: BLE001
            await self._update_job(
                job_id,
                status="failed",
                error_message=str(exc)[:500],
                completed_at=datetime.now(UTC),
            )
