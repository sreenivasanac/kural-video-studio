"""The worker process: `uv run lucid-worker`. Reads talks and renders media side by side,
taking jobs from the shared database."""

from __future__ import annotations

import logging
import os
import signal
import socket
import threading

from lucid_core import budget, cache, jobs, pipeline
from lucid_core.config import get_settings
from lucid_core.db import migrate

log = logging.getLogger("lucid.worker")

IDLE_SEC = 1.0
PRUNE_EVERY_SEC = 86400


def _keep_lease(job_id: str, worker_id: str, done: threading.Event) -> None:
    """Renew the lease while the job runs; the job itself notices when it has been lost."""
    while not done.wait(get_settings().job_lease_sec / 3):
        try:
            jobs.renew(job_id, worker_id)
            jobs.heartbeat(worker_id)
        except jobs.LostLease:
            return
        except Exception:
            log.exception("Could not renew the lease; trying again")


def work_once(
    worker_id: str,
    kinds: tuple[str, ...] = jobs.READING + jobs.MEDIA,
    stopping: threading.Event | None = None,
) -> bool:
    """Claim and run one job of these kinds. False when there was nothing to do."""
    job = jobs.claim(worker_id, kinds)
    if job is None:
        return False
    log.info("Starting %s job %s (attempt %s)", job.kind, job.id, job.attempt)
    done = threading.Event()
    keeper = threading.Thread(target=_keep_lease, args=(job.id, worker_id, done), daemon=True)
    keeper.start()
    try:
        pipeline.run_job(job, worker_id, stopping)
    finally:
        done.set()
        keeper.join()
    return True


def _lane(worker_id: str, kinds: tuple[str, ...], stop: threading.Event) -> None:
    """Take jobs of these kinds, one at a time, until the worker is told to stop."""
    while not stop.is_set():
        try:
            jobs.heartbeat(worker_id)
            if work_once(worker_id, kinds, stop):
                continue
        except Exception:
            log.exception("Worker loop error")
        stop.wait(IDLE_SEC)


def _maintain() -> None:
    try:
        budget.settle_abandoned()
        pipeline.prune()
    except Exception:
        log.exception("Maintenance failed; jobs continue")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    # httpx logs full URLs, which can carry signed storage links.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    get_settings().validate_startup()
    migrate()
    cache.clear_scratch()
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())
    # Renders have their own lanes, so a two-hour one never holds up a new talk.
    lanes = [(f"{worker_id}:read", jobs.READING)]
    lanes += [
        (f"{worker_id}:media-{n}", jobs.MEDIA)
        for n in range(get_settings().max_concurrent_ffmpeg_renders)
    ]
    threads = [
        threading.Thread(target=_lane, args=(name, kinds, stop), name=name) for name, kinds in lanes
    ]
    for thread in threads:
        thread.start()
    log.info("Worker %s is ready", worker_id)
    while not stop.is_set():
        _maintain()
        stop.wait(PRUNE_EVERY_SEC)
    for thread in threads:
        thread.join()


if __name__ == "__main__":
    main()
