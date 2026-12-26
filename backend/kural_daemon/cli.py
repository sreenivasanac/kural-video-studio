"""Local Mac M4 Pro daemon CLI (health probe & Tailscale pairing stub)."""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
from typing import Any

import httpx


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
        for name in ("yt-dlp", "ffmpeg", "claude", "tailscale")
    }
    local_services = {
        "ollama": _probe_http_sync("http://127.0.0.1:11434/api/tags"),
        "lmstudio": _probe_http_sync("http://127.0.0.1:1234/v1/models"),
        "apple_fm_bridge": _probe_http_sync("http://127.0.0.1:8743/health"),
    }
    return {
        "status": "ok",
        "service": "kural-daemon",
        "version": "0.1.0",
        "host": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
            "python": platform.python_version(),
        },
        "tools": tools,
        "local_services": local_services,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="kural-daemon",
        description="Kural Video Studio local Mac M4 Pro daemon CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("health", help="Probe local CLI tools and LLM bridges as JSON.")

    pair_cmd = sub.add_parser("pair", help="Pair this daemon with a Kural control plane (stub).")
    pair_cmd.add_argument("--server", required=True, help="Control plane URL, e.g. https://kural.pragnyalabs.com")
    pair_cmd.add_argument("--token", required=True, help="One-time pairing token from Settings.")

    args = parser.parse_args(argv)
    if args.command == "health":
        print(json.dumps(collect_daemon_health(), indent=2))
        return 0

    if args.command == "pair":
        print(
            json.dumps(
                {
                    "status": "stub",
                    "message": "Tailscale/Ed25519 daemon pairing activates in M2.",
                    "server": args.server,
                    "token_received": bool(args.token),
                },
                indent=2,
            )
        )
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
