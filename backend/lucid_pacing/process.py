"""Running ffmpeg or yt-dlp while someone may press Stop."""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
from collections.abc import Callable
from typing import Any

POLL_SEC = 0.25


def run_watched(
    command: list[str], tick: Callable[[str], None], timeout: float | None = None, **options: Any
) -> subprocess.CompletedProcess[str]:
    """Like subprocess.run, but calls `tick` with the end of the output while the command runs.
    Whatever `tick` raises stops the command first. Files, not pipes, so output can't block it."""

    ends = time.monotonic() + timeout if timeout else None
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = subprocess.Popen(command, stdout=out, stderr=err, **options)
        try:
            while True:
                try:
                    process.wait(POLL_SEC)
                    break
                except subprocess.TimeoutExpired:
                    # pread: the child shares this file's position, so it must not be moved.
                    tick(_tail(out))
                    if ends and time.monotonic() > ends:
                        raise subprocess.TimeoutExpired(command, timeout or 0) from None
        except BaseException:
            process.kill()
            process.wait()
            raise
        return subprocess.CompletedProcess(command, process.returncode, _all(out), _all(err))


def _tail(file: Any, size: int = 4096) -> str:

    length = os.fstat(file.fileno()).st_size
    return os.pread(file.fileno(), size, max(0, length - size)).decode(errors="replace")


def _all(file: Any) -> str:
    file.seek(0)
    return file.read().decode(errors="replace")
