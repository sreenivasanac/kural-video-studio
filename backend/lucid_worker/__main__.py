"""The worker process: `uv run lucid-worker`. Runs one job at a time from the shared database."""

from __future__ import annotations

import logging
import os
import signal
import socket
import threading
import time

from lucid_core import budget, jobs, pipeline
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


def work_once(worker_id: str) -> bool:
    """Claim and run one job. False when there was nothing to do."""
    job = jobs.claim(worker_id)
    if job is None:
        return False
    log.info("Starting %s job %s (attempt %s)", job.kind, job.id, job.attempt)
    done = threading.Event()
    keeper = threading.Thread(target=_keep_lease, args=(job.id, worker_id, done), daemon=True)
    keeper.start()
    try:
        pipeline.run_job(job, worker_id)
    finally:
        done.set()
        keeper.join()
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    # httpx logs full URLs, which can carry signed storage links.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    get_settings().validate_startup()
    migrate()
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())
    log.info("Worker %s is ready", worker_id)
    pruned_at = float("-inf")
    while not stop.is_set():
        try:
            jobs.heartbeat(worker_id)
            if time.monotonic() - pruned_at > PRUNE_EVERY_SEC:
                try:
                    budget.settle_abandoned()
                    pipeline.prune()
                except Exception:
                    log.exception("Maintenance failed; jobs continue")
                pruned_at = time.monotonic()
            if work_once(worker_id):
                continue
        except Exception:
            log.exception("Worker loop error")
        stop.wait(IDLE_SEC)


if __name__ == "__main__":
    main()
