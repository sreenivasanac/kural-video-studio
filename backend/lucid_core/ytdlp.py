"""yt-dlp as a subprocess: no cookies, no user config, a minimal environment, no shell."""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from lucid_core import media
from lucid_core.config import get_settings
from lucid_core.errors import LucidError
from lucid_pacing.process import run_watched

log = logging.getLogger("lucid.ytdlp")

DOWNLOAD_SEC = 7200

SAFE_FLAGS = [
    "--ignore-config",
    "--no-cookies",
    "--no-cookies-from-browser",
    "--no-playlist",
    "--no-warnings",
]

# (text in yt-dlp's error, code, message). First match wins.
_ERRORS = [
    ("not a bot", "blocked", "YouTube blocked this server from downloading the video."),
    (
        "confirm your age",
        "age_restricted",
        "This video is age-restricted, so it can't be opened here.",
    ),
    (
        "age-restricted",
        "age_restricted",
        "This video is age-restricted, so it can't be opened here.",
    ),
    ("private video", "private", "This video is private."),
    ("members-only", "private", "This video is for channel members only."),
    (
        "not available in your country",
        "region_blocked",
        "This video isn't available in this region.",
    ),
    ("premieres in", "not_ready", "This video hasn't premiered yet."),
    ("live event", "not_ready", "This live stream hasn't finished yet."),
    ("no video could be found", "not_a_video", "That post doesn't have a video."),
    ("video unavailable", "deleted", "This video is no longer available."),
    ("has been removed", "deleted", "This video is no longer available."),
    ("terminated", "deleted", "This video is no longer available."),
    ("http error 429", "blocked", "The site is limiting downloads right now."),
]


def plugin_flags() -> list[str]:
    """`--plugin-dirs` only when the folder exists: yt-dlp aborts on a missing one."""
    folder = get_settings().ytdlp_plugin_dir
    return ["--plugin-dirs", folder] if folder and Path(folder).is_dir() else []


def plugin_status() -> str:
    folder = get_settings().ytdlp_plugin_dir
    return "not set" if not folder else "ready" if Path(folder).is_dir() else "missing"


def build_command(args: list[str], url: str, proxy: str = "") -> list[str]:
    route = ["--proxy", proxy] if proxy else []
    return [get_settings().ytdlp_binary, *SAFE_FLAGS, *plugin_flags(), *route, *args, "--", url]


def _environment() -> dict[str, str]:
    """Only what yt-dlp and its JavaScript runtime need, so our keys are never passed on."""
    return {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TMPDIR") if k in os.environ}


def classify_error(stderr: str) -> LucidError:
    lowered = stderr.lower().replace("’", "'")
    for needle, code, message in _ERRORS:
        if needle in lowered:
            return LucidError(422, code, message)
    return LucidError(502, "fetch_failed", "That video couldn't be fetched.")


Tick = Callable[[float], None]
_PERCENT = re.compile(r"([\d.]+)%")


def _start(command: list[str], timeout: int, tick: Tick | None) -> subprocess.CompletedProcess[str]:
    if tick is None:
        return subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, env=_environment()
        )

    def watch(output: str) -> None:
        shown = _PERCENT.findall(output)
        tick(float(shown[-1]) / 100 if shown else 0)

    return run_watched(command, watch, timeout, env=_environment())


def run(args: list[str], url: str, timeout: int = 1800, tick: Tick | None = None) -> str:
    """Try the optional proxy first, then a direct connection. `tick` hears how far a download is,
    and stops it by raising."""
    proxy = get_settings().ytdlp_proxy_url
    failure = LucidError(502, "fetch_failed", "That video couldn't be fetched.")
    for route in dict.fromkeys([proxy, ""]):
        try:
            done = _start(build_command(args, url, route), timeout, tick)
        except subprocess.TimeoutExpired:
            failure = LucidError(504, "fetch_failed", "Fetching that video took too long.")
            continue
        except FileNotFoundError as error:
            raise LucidError(
                503, "fetch_failed", "yt-dlp isn't installed on this server."
            ) from error
        if done.returncode == 0:
            return done.stdout
        failure = classify_error(done.stderr)
        # A proxy address can hold a password, so it never reaches the log.
        text = done.stderr.replace(proxy, "<proxy>") if proxy else done.stderr
        log.warning("yt-dlp %s (%s): %s", failure.code, "proxy" if route else "direct", text[-300:])
        if failure.code not in ("blocked", "fetch_failed", "region_blocked"):
            break  # another network route can't change a private or deleted video
    raise failure


def metadata(url: str) -> dict[str, Any]:
    info = json.loads(run(["--dump-single-json", "--skip-download"], url, timeout=120))
    return info["entries"][0] if info.get("entries") else info


def _download(url: str, folder: Path, args: list[str], tick: Tick | None, timeout: int) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    limit = f"{get_settings().render_source_max_mb}M"
    shown = ["--newline", "--progress-template", "%(progress._percent_str)s"] if tick else []
    run(
        [*args, *shown, "--max-filesize", limit, "-o", str(folder / "source.%(ext)s")],
        url,
        timeout,
        tick,
    )
    found = [p for p in folder.glob("source.*") if p.suffix not in (".part", ".ytdl")]
    if not found:
        raise LucidError(422, "too_large", f"That video is larger than {limit}B.")
    return found[0]


def download_audio(url: str, folder: Path, tick: Tick | None = None) -> Path:
    wanted = ["-f", "bestaudio[ext=m4a]/bestaudio/best"]
    return _download(url, folder, wanted, tick, DOWNLOAD_SEC)


def download_video(url: str, folder: Path, tick: Tick | None = None) -> Path:
    """Up to 720p H.264 MP4, which every browser can play and seek. A long talk that is too large
    at 720p comes at 480p."""
    for height in (720, 480):
        wanted = f"bv*[height<={height}][vcodec^=avc1]+ba[ext=m4a]/b[height<={height}][ext=mp4]"
        if height == 720:
            wanted += "/b[ext=mp4]"
        arguments = ["-f", wanted, "--merge-output-format", "mp4"]
        try:
            path = _download(url, folder, arguments, tick, DOWNLOAD_SEC)
            if media.probe(path)["kind"] == "video":
                return path
        except LucidError as error:
            # Over the size limit yt-dlp skips a stream, which leaves no file, or only the sound.
            if error.code not in ("too_large", "no_audio"):
                raise
        for leftover in folder.glob("source.*"):
            leftover.unlink(missing_ok=True)
    limit = f"{get_settings().render_source_max_mb} MB"
    raise LucidError(422, "too_large", f"That video is larger than {limit}.")


def captions(url: str, folder: Path) -> tuple[str, str] | None:
    """The original-language captions as (language, json3), or None if there are none."""
    folder.mkdir(parents=True, exist_ok=True)
    info = metadata(url)
    language = (info.get("language") or "en").split("-")[0]
    manual, automatic = info.get("subtitles") or {}, info.get("automatic_captions") or {}
    options = [k for k in manual if k.split("-")[0] == language]
    options += [f"{language}-orig"] if f"{language}-orig" in automatic else []
    options += [language] if language in automatic else []
    if not options:
        return None
    track = options[0]
    run(
        [
            "--skip-download",
            "--write-subs",
            "--write-auto-subs",
            "--sub-langs",
            re.escape(track),
            "--sub-format",
            "json3",
            "-o",
            str(folder / "captions.%(ext)s"),
        ],
        url,
        timeout=300,
    )
    files = list(folder.glob("captions.*.json3"))
    return (language, files[0].read_text()) if files else None
