"""Mac M4 Pro daemon pairing, local health HTTP endpoint, outbound WS worker, and launchd plist."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import platform
import plistlib
import shutil
import subprocess
from pathlib import Path
from typing import Any

import httpx
import websockets

DEFAULT_CONFIG_PATH = Path.home() / ".kural" / "daemon.json"
DEFAULT_LAUNCHD_PATH = Path.home() / "Library" / "LaunchAgents" / "com.kural.daemon.plist"


def load_daemon_config(config_path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    if not config_path.exists():
        raise FileNotFoundError(f"Daemon config not found at {config_path}. Run 'kural-daemon pair' first.")
    data = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid daemon config JSON.")
    return data


def save_daemon_config(config: dict[str, Any], config_path: Path = DEFAULT_CONFIG_PATH) -> Path:
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    with contextlib.suppress(OSError):
        os.chmod(config_path, 0o600)
    return config_path


def detect_tailscale_host() -> str | None:
    if not shutil.which("tailscale"):
        return None
    try:
        res = subprocess.run(
            ["tailscale", "status", "--json"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if res.returncode != 0:
            return None
        payload = json.loads(res.stdout)
        dns_name = (payload.get("Self") or {}).get("DNSName")
        return str(dns_name).rstrip(".") if dns_name else None
    except Exception:
        return None


def detect_capabilities() -> list[str]:
    caps: list[str] = []
    if shutil.which("yt-dlp"):
        caps.append("yt-dlp")
    if shutil.which("ffmpeg"):
        caps.append("ffmpeg")
        try:
            enc = subprocess.run(
                ["ffmpeg", "-hide_banner", "-encoders"],
                capture_output=True,
                text=True,
                timeout=8,
            )
            if enc.returncode == 0 and "h264_videotoolbox" in enc.stdout:
                caps.append("h264_videotoolbox")
        except Exception:
            pass
    try:
        import pysilero_vad  # noqa: F401

        caps.append("pysilero_vad")
    except Exception:
        pass
    if shutil.which("claude"):
        caps.append("claude_cli")
    if platform.system() == "Darwin":
        caps.append("apple_darwin")
    return caps


def pair_with_server(
    server_url: str,
    token: str,
    *,
    name: str | None = None,
    tailscale_host: str | None = None,
    config_path: Path = DEFAULT_CONFIG_PATH,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    base = server_url.rstrip("/")
    payload = {
        "token": token,
        "name": name or platform.node() or "mac-daemon",
        "tailscale_host": tailscale_host or detect_tailscale_host(),
        "capabilities": detect_capabilities(),
    }
    if client is not None:
        resp = client.post(f"{base}/api/daemon/pair", json=payload, timeout=15.0)
    else:
        with httpx.Client(timeout=15.0) as http:
            resp = http.post(f"{base}/api/daemon/pair", json=payload)
    resp.raise_for_status()
    data = resp.json()
    cfg = {
        "server_url": base,
        "daemon_id": data["daemon_id"],
        "name": data["name"],
        "hmac_secret": data["hmac_secret"],
        "ws_path": data.get("ws_path", "/api/daemon/ws"),
    }
    save_daemon_config(cfg, config_path)
    return {"status": "paired", "daemon_id": cfg["daemon_id"], "name": cfg["name"], "config_path": str(config_path)}


def _http_ws_url(server_url: str, ws_path: str) -> str:
    base = server_url.rstrip("/")
    if base.startswith("https://"):
        ws_base = "wss://" + base[len("https://") :]
    elif base.startswith("http://"):
        ws_base = "ws://" + base[len("http://") :]
    else:
        ws_base = "wss://" + base
    return ws_base + (ws_path if ws_path.startswith("/") else f"/{ws_path}")


async def start_local_health_server(
    health_fn: Any,
    *,
    host: str = "127.0.0.1",
    port: int = 8742,
) -> asyncio.AbstractServer:
    """Serve ``GET /api/health`` locally so the Chrome/Comet extension detects the daemon."""

    async def _handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            raw_head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5.0)
            first_line = raw_head.split(b"\r\n", 1)[0].decode("ascii", errors="replace")
            parts = first_line.split()
            method = parts[0] if parts else "GET"
            path = parts[1].split("?", 1)[0] if len(parts) > 1 else "/"

            if method == "OPTIONS":
                headers = (
                    "HTTP/1.1 204 No Content\r\n"
                    "Access-Control-Allow-Origin: *\r\n"
                    "Access-Control-Allow-Methods: GET, OPTIONS\r\n"
                    "Access-Control-Allow-Headers: *\r\n"
                    "Content-Length: 0\r\n\r\n"
                )
                writer.write(headers.encode("ascii"))
                await writer.drain()
                return

            if method == "GET" and path in {"/api/health", "/health"}:
                body = json.dumps(health_fn()).encode("utf-8")
                status_line = "HTTP/1.1 200 OK"
            else:
                body = json.dumps({"detail": "Not found"}).encode("utf-8")
                status_line = "HTTP/1.1 404 Not Found"

            resp = (
                f"{status_line}\r\n"
                "Content-Type: application/json\r\n"
                "Access-Control-Allow-Origin: *\r\n"
                f"Content-Length: {len(body)}\r\n"
                "Connection: close\r\n\r\n"
            ).encode("ascii") + body
            writer.write(resp)
            await writer.drain()
        except Exception:  # noqa: BLE001
            pass
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    return await asyncio.start_server(_handle, host, port)


async def run_daemon_loop(
    health_fn: Any,
    *,
    config_path: Path = DEFAULT_CONFIG_PATH,
    port: int = 8742,
    heartbeat_sec: float = 20.0,
) -> None:
    """Run local health HTTP server and persistent outbound WS connection with backoff."""
    cfg = load_daemon_config(config_path)
    ws_url = _http_ws_url(cfg["server_url"], cfg.get("ws_path", "/api/daemon/ws"))
    local_srv = await start_local_health_server(health_fn, port=port)
    backoff = 1.0
    try:
        while True:
            try:
                async with websockets.connect(ws_url, ping_interval=20, ping_timeout=20) as ws:
                    await ws.send(
                        json.dumps(
                            {
                                "type": "auth",
                                "daemon_id": cfg["daemon_id"],
                                "secret": cfg["hmac_secret"],
                            }
                        )
                    )
                    backoff = 1.0
                    while True:
                        await ws.send(
                            json.dumps(
                                {
                                    "type": "heartbeat",
                                    "capabilities": detect_capabilities(),
                                }
                            )
                        )
                        try:
                            await asyncio.wait_for(ws.recv(), timeout=heartbeat_sec)
                        except TimeoutError:
                            continue
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                await asyncio.sleep(backoff)
                backoff = min(60.0, backoff * 2.0)
    finally:
        local_srv.close()
        await local_srv.wait_closed()


def render_launchd_plist(
    *,
    python_bin: str,
    workdir: str,
    config_path: Path = DEFAULT_CONFIG_PATH,
    port: int = 8742,
) -> bytes:
    """Build macOS ``launchd`` plist bytes for ``com.kural.daemon``."""
    log_dir = Path.home() / "Library" / "Logs" / "kural-daemon"
    plist = {
        "Label": "com.kural.daemon",
        "ProgramArguments": [
            python_bin,
            "-m",
            "kural_daemon.cli",
            "run",
            "--config",
            str(config_path),
            "--port",
            str(port),
        ],
        "WorkingDirectory": workdir,
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(log_dir / "stdout.log"),
        "StandardErrorPath": str(log_dir / "stderr.log"),
        "EnvironmentVariables": {
            "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
        },
    }
    return plistlib.dumps(plist)
