"""Local Mac M4 Pro daemon CLI (health probe, pairing, WS runner, and launchd install)."""

from __future__ import annotations

import argparse
import asyncio
import json
import platform
import shutil
import sys
from pathlib import Path
from typing import Any

import httpx

from kural_daemon.worker import (
    DEFAULT_CONFIG_PATH,
    DEFAULT_LAUNCHD_PATH,
    detect_capabilities,
    pair_with_server,
    render_launchd_plist,
    run_daemon_loop,
)


def _probe_http_sync(url: str) -> bool:
    try:
        with httpx.Client(timeout=0.4) as client:
            resp = client.get(url)
            return 200 <= resp.status_code < 300
    except Exception:  # noqa: BLE001
        return False


def collect_daemon_health() -> dict[str, Any]:
    """Collect local M4 Pro / host capability probe without touching secrets."""
    tools = {
        name: {"available": shutil.which(name) is not None, "path": shutil.which(name)}
        for name in ("yt-dlp", "ffmpeg", "ffprobe", "claude", "tailscale")
    }
    caps = detect_capabilities()
    local_services = {
        "ollama": _probe_http_sync("http://127.0.0.1:11434/api/tags"),
        "lmstudio": _probe_http_sync("http://127.0.0.1:1234/v1/models"),
        "apple_fm_bridge": _probe_http_sync("http://127.0.0.1:8743/health"),
    }
    return {
        "status": "ok",
        "service": "kural-daemon",
        "version": "0.2.0",
        "host": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "capabilities": caps,
        "h264_videotoolbox": "h264_videotoolbox" in caps,
        "pysilero_vad": "pysilero_vad" in caps,
        "tools": tools,
        "local_services": local_services,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="kural-daemon",
        description="Kural Video Studio local Mac M4 Pro daemon CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("health", help="Probe local CLI tools, codecs, VAD, and LLM bridges as JSON.")

    pair_cmd = sub.add_parser("pair", help="Pair this daemon with a Kural control plane.")
    pair_cmd.add_argument("--server", required=True, help="Control plane URL, e.g. https://kural.pragnyalabs.com")
    pair_cmd.add_argument("--token", required=True, help="One-time pairing token from Settings.")
    pair_cmd.add_argument("--name", default=None, help="Display hostname for this daemon.")
    pair_cmd.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)

    run_cmd = sub.add_parser("run", help="Run local health server and outbound WS daemon loop.")
    run_cmd.add_argument("--port", type=int, default=8742)
    run_cmd.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)

    launchd_cmd = sub.add_parser("install-launchd", help="Write macOS launchd plist for auto-start.")
    launchd_cmd.add_argument("--dry-run", action="store_true")
    launchd_cmd.add_argument("--port", type=int, default=8742)
    launchd_cmd.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)

    args = parser.parse_args(argv)
    if args.command == "health":
        print(json.dumps(collect_daemon_health(), indent=2))
        return 0

    if args.command == "pair":
        result = pair_with_server(
            args.server,
            args.token,
            name=args.name,
            config_path=args.config,
        )
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "run":
        asyncio.run(run_daemon_loop(collect_daemon_health, config_path=args.config, port=args.port))
        return 0

    if args.command == "install-launchd":
        workdir = str(Path(__file__).resolve().parents[1])
        plist_bytes = render_launchd_plist(
            python_bin=sys.executable,
            workdir=workdir,
            config_path=args.config,
            port=args.port,
        )
        if args.dry_run:
            print(plist_bytes.decode("utf-8"))
            return 0
        DEFAULT_LAUNCHD_PATH.parent.mkdir(parents=True, exist_ok=True)
        (Path.home() / "Library" / "Logs" / "kural-daemon").mkdir(parents=True, exist_ok=True)
        DEFAULT_LAUNCHD_PATH.write_bytes(plist_bytes)
        print(json.dumps({"status": "installed", "plist": str(DEFAULT_LAUNCHD_PATH)}, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
