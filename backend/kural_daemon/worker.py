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
import tempfile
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


async def execute_claimed_job(
    cfg: dict[str, Any],
    job_payload: dict[str, Any],
    ws: Any | None = None,
) -> None:
    """Execute a claimed ``local_daemon`` render job locally and upload the artifact."""
    from kural_core.contracts import PacingConfig
    from kural_core.ingestion import YtDlpWrapper
    from kural_pacing import (
        ChapterMarker,
        build_edl_from_intervals,
        detect_speech_intervals,
        extract_pcm_wav_16k,
        render_car_m4a,
        render_paced_mp4,
        slice_and_rebase_edl,
    )

    job_id = str(job_payload["job_id"])
    job_type = str(job_payload["job_type"])
    video_id = str(job_payload["video_id"])
    source_url = str(job_payload["source_url"])
    title = str(job_payload.get("title") or video_id)
    params = dict(job_payload.get("params_json") or {})
    raw_chapters = job_payload.get("chapters") or []
    chapters = [
        ChapterMarker(
            title=str(c["title"]),
            start_ms=max(0, int(c.get("start_ms", 0))),
            end_ms=int(c["end_ms"]) if c.get("end_ms") is not None else None,
        )
        for c in raw_chapters
        if isinstance(c, dict) and c.get("title")
    ]

    headers = {
        "X-Kural-Daemon-Id": str(cfg["daemon_id"]),
        "X-Kural-Daemon-Secret": str(cfg["hmac_secret"]),
    }
    complete_url = f"{str(cfg['server_url']).rstrip('/')}/api/daemon/jobs/{job_id}/complete"

    async def _send_progress(pct: int) -> None:
        if ws is not None:
            with contextlib.suppress(Exception):
                await ws.send(json.dumps({"type": "job_progress", "job_id": job_id, "progress_pct": pct}))

    try:
        with tempfile.TemporaryDirectory(prefix=f"kural_daemon_{job_id[:8]}_") as tmpdir:
            tmp = Path(tmpdir)
            ytdlp = YtDlpWrapper()
            media_ref = (
                await ytdlp.download_video(source_url, video_id, tmp)
                if job_type == "pace_mp4"
                else await ytdlp.download_audio(source_url, video_id, tmp)
            )
            src_path = Path(media_ref.local_path or "")
            await _send_progress(35)

            pacing_cfg = PacingConfig.model_validate(params.get("pacing") or {})
            pcm_wav = await extract_pcm_wav_16k(src_path, tmp / "pcm16.wav")
            intervals, total_ms, _engine = await asyncio.to_thread(
                detect_speech_intervals,
                pcm_wav,
                threshold=pacing_cfg.vad_threshold,
            )
            await _send_progress(60)

            edl = build_edl_from_intervals(intervals, total_ms, pacing_cfg)
            ch_start = params.get("chapter_range_start_ms")
            ch_end = params.get("chapter_range_end_ms")
            if ch_start is not None or ch_end is not None:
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

            ext = "mp4" if job_type == "pace_mp4" else "m4a"
            out_path = tmp / f"{job_id}.{ext}"
            if job_type == "pace_mp4":
                res = await render_paced_mp4(src_path, out_path, edl, chapters=chapters or None, title=title)
            else:
                res = await render_car_m4a(src_path, out_path, edl, chapters=chapters or None, title=title)
            await _send_progress(90)

            mime = "video/mp4" if ext == "mp4" else "audio/mp4"
            form_data = {
                "status": "completed",
                "duration_ms": str(res.duration_ms),
                "time_map_json": json.dumps(res.time_map),
                "encoder_used": res.encoder_used,
            }
            if res.lufs_integrated is not None:
                form_data["lufs_integrated"] = str(res.lufs_integrated)

            async with httpx.AsyncClient(timeout=300.0) as client:
                with out_path.open("rb") as fh:
                    resp = await client.post(
                        complete_url,
                        headers=headers,
                        data=form_data,
                        files={"file": (out_path.name, fh, mime)},
                    )
                    resp.raise_for_status()
    except asyncio.CancelledError:
        async def _report_cancel() -> None:
            with contextlib.suppress(Exception):
                async with httpx.AsyncClient(timeout=2.5) as client:
                    await client.post(
                        complete_url,
                        headers=headers,
                        data={"status": "failed", "error_message": "Daemon disconnected during render."},
                    )

        with contextlib.suppress(Exception):
            await asyncio.wait_for(asyncio.shield(_report_cancel()), timeout=3.0)
        raise
    except Exception as exc:  # noqa: BLE001
        with contextlib.suppress(Exception):
            async with httpx.AsyncClient(timeout=20.0) as client:
                await client.post(
                    complete_url,
                    headers=headers,
                    data={"status": "failed", "error_message": str(exc)[:500]},
                )


async def _claim_and_drain_jobs(
    cfg: dict[str, Any],
    ws: Any,
    claim_sem: asyncio.Semaphore,
) -> None:
    async with claim_sem:
        claim_url = f"{str(cfg['server_url']).rstrip('/')}/api/daemon/jobs/claim"
        headers = {
            "X-Kural-Daemon-Id": str(cfg["daemon_id"]),
            "X-Kural-Daemon-Secret": str(cfg["hmac_secret"]),
        }
        async with httpx.AsyncClient(timeout=20.0) as client:
            while True:
                try:
                    resp = await client.post(claim_url, headers=headers)
                    if resp.status_code == 204:
                        return
                    resp.raise_for_status()
                    job_payload = resp.json()
                except Exception:  # noqa: BLE001
                    return
                await execute_claimed_job(cfg, job_payload, ws=ws)


async def _heartbeat_sender(ws: Any, heartbeat_sec: float) -> None:
    """Emit periodic heartbeats on a fixed interval independent of inbound messages."""
    while True:
        await asyncio.sleep(heartbeat_sec)
        await ws.send(
            json.dumps(
                {
                    "type": "heartbeat",
                    "capabilities": detect_capabilities(),
                }
            )
        )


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
    claim_sem = asyncio.Semaphore(1)
    backoff = 1.0
    try:
        while True:
            worker_tasks: set[asyncio.Task[None]] = set()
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
                    raw_ready = await asyncio.wait_for(ws.recv(), timeout=15.0)
                    ready_msg = json.loads(raw_ready)
                    if ready_msg.get("type") != "ready":
                        raise RuntimeError(f"Unexpected daemon auth response: {ready_msg}")
                    backoff = 1.0

                    # Drain any waiting/queued local_daemon jobs immediately upon connecting
                    initial_drain = asyncio.create_task(_claim_and_drain_jobs(cfg, ws, claim_sem))
                    worker_tasks.add(initial_drain)
                    initial_drain.add_done_callback(worker_tasks.discard)

                    async def _receiver(
                        socket: Any = ws,
                        tasks: set[asyncio.Task[None]] = worker_tasks,
                    ) -> None:
                        async for raw in socket:
                            try:
                                msg = json.loads(raw)
                            except json.JSONDecodeError:
                                continue
                            if msg.get("type") in {"job_available", "ready"} or msg.get("promoted_jobs"):
                                drain_task = asyncio.create_task(
                                    _claim_and_drain_jobs(cfg, socket, claim_sem)
                                )
                                tasks.add(drain_task)
                                drain_task.add_done_callback(tasks.discard)

                    hb_task = asyncio.create_task(_heartbeat_sender(ws, heartbeat_sec))
                    recv_task = asyncio.create_task(_receiver())
                    done, pending = await asyncio.wait(
                        {hb_task, recv_task}, return_when=asyncio.FIRST_COMPLETED
                    )
                    for t in pending:
                        t.cancel()
                    for t in pending:
                        with contextlib.suppress(asyncio.CancelledError, Exception):
                            await t
                    for t in done:
                        exc = t.exception()
                        if exc is not None:
                            raise exc
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                await asyncio.sleep(backoff)
                backoff = min(60.0, backoff * 2.0)
            finally:
                for t in list(worker_tasks):
                    t.cancel()
                for t in list(worker_tasks):
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await t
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
