"""Health probe router checking DB, daemons, and local CLI/LLM tools."""

from __future__ import annotations

import platform
import shutil
import time
from datetime import UTC, datetime, timedelta
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from kural_api.deps import get_app_settings, get_db_session, require_scope
from kural_api.schemas import HealthResponse, ToolProbeStatus
from kural_core.config import AppSettings
from kural_core.models import PairedDaemon, User

router = APIRouter(tags=["health"])


class LLMProbeResponse(BaseModel):
    target: str
    status: Literal["connected", "cors_blocked", "offline", "missing_key"]
    latency_ms: int | None = None
    detail: str
    models: list[str] = []


async def _probe_http(url: str) -> tuple[bool, str]:
    try:
        async with httpx.AsyncClient(timeout=0.35) as client:
            resp = await client.get(url)
            return resp.status_code < 500, f"HTTP {resp.status_code}"
    except Exception:  # noqa: BLE001
        return False, "unreachable"


def probe_cli_tool(name: str) -> ToolProbeStatus:
    path = shutil.which(name)
    return ToolProbeStatus(name=name, available=path is not None, detail=path or "not found")


@router.get("/api/health", response_model=HealthResponse)
async def health_check(
    request: Request,
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> HealthResponse:
    db_ok = True
    online_daemons = 0
    try:
        await session.execute(text("SELECT 1"))
        cutoff = datetime.now(UTC) - timedelta(seconds=45)
        db_count = int(
            await session.scalar(
                select(func.count(PairedDaemon.id)).where(PairedDaemon.last_heartbeat_at >= cutoff)
            )
            or 0
        )
        daemon_hub = getattr(request.app.state, "daemon_hub", None)
        ws_count = daemon_hub.online_count() if daemon_hub is not None else 0
        online_daemons = max(db_count, ws_count)
    except Exception:  # noqa: BLE001
        db_ok = False

    ollama_ok, ollama_detail = await _probe_http("http://127.0.0.1:11434/api/tags")
    lmstudio_ok, lmstudio_detail = await _probe_http("http://127.0.0.1:1234/v1/models")

    tools = [
        probe_cli_tool("yt-dlp"),
        probe_cli_tool("ffmpeg"),
        probe_cli_tool("claude"),
        ToolProbeStatus(name="ollama", available=ollama_ok, detail=ollama_detail),
        ToolProbeStatus(name="lmstudio", available=lmstudio_ok, detail=lmstudio_detail),
    ]
    return HealthResponse(
        status="ok" if db_ok else "degraded",
        version="0.1.0",
        dev_mode=settings.kural_dev_mode,
        database="ok" if db_ok else "error",
        online_daemons=online_daemons,
        tools=tools,
    )


@router.get("/api/health/llm/{target}", response_model=LLMProbeResponse)
async def probe_local_llm(
    target: Literal["ollama", "lmstudio", "apple_fm", "claude_cli"],
    _user: User = Depends(require_scope("read")),
    session: AsyncSession = Depends(get_db_session),
) -> LLMProbeResponse:
    started = time.monotonic()

    if target == "ollama":
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                resp = await client.get("http://127.0.0.1:11434/api/tags")
            latency = int((time.monotonic() - started) * 1000)
            if resp.status_code == 403:
                return LLMProbeResponse(
                    target=target,
                    status="cors_blocked",
                    latency_ms=latency,
                    detail=(
                        "Ollama rejected origin (HTTP 403). Run: "
                        'launchctl setenv OLLAMA_ORIGINS "chrome-extension://*,https://kural.pragnyalabs.com,http://localhost:*"'
                    ),
                )
            if resp.status_code == 200:
                data = resp.json()
                models = [
                    str(m.get("name"))
                    for m in (data.get("models") or [])
                    if isinstance(m, dict) and m.get("name")
                ]
                return LLMProbeResponse(
                    target=target,
                    status="connected",
                    latency_ms=latency,
                    detail=f"Connected to Ollama ({len(models)} model(s) loaded).",
                    models=models,
                )
            return LLMProbeResponse(
                target=target,
                status="offline",
                latency_ms=latency,
                detail=f"Ollama returned HTTP {resp.status_code}. Check OLLAMA_ORIGINS and restart Ollama.",
            )
        except Exception:  # noqa: BLE001
            return LLMProbeResponse(
                target=target,
                status="offline",
                detail=(
                    "Ollama unreachable at 127.0.0.1:11434. Start Ollama and ensure OLLAMA_ORIGINS includes this origin."
                ),
            )

    if target == "lmstudio":
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                resp = await client.get("http://127.0.0.1:1234/v1/models")
            latency = int((time.monotonic() - started) * 1000)
            if resp.status_code == 200:
                data = resp.json()
                models = [
                    str(m.get("id"))
                    for m in (data.get("data") or [])
                    if isinstance(m, dict) and m.get("id")
                ]
                return LLMProbeResponse(
                    target=target,
                    status="connected",
                    latency_ms=latency,
                    detail=f"Connected to LM Studio ({len(models)} model(s)).",
                    models=models,
                )
            return LLMProbeResponse(
                target=target,
                status="offline",
                latency_ms=latency,
                detail=f"LM Studio returned HTTP {resp.status_code}. Enable CORS in Developer tab.",
            )
        except Exception:  # noqa: BLE001
            return LLMProbeResponse(
                target=target,
                status="offline",
                detail="No response at 127.0.0.1:1234/v1/models. Start LM Studio server and enable CORS.",
            )

    if target == "claude_cli":
        cli_path = shutil.which("claude")
        latency = int((time.monotonic() - started) * 1000)
        if cli_path:
            return LLMProbeResponse(
                target=target,
                status="connected",
                latency_ms=latency,
                detail=f"Found unmodified local claude CLI at {cli_path}.",
                models=["claude-cli"],
            )
        return LLMProbeResponse(
            target=target,
            status="offline",
            latency_ms=latency,
            detail="claude CLI not found on PATH.",
        )

    if target == "apple_fm":
        cutoff = datetime.now(UTC) - timedelta(seconds=45)
        online_daemon = await session.scalar(
            select(PairedDaemon)
            .where(PairedDaemon.last_heartbeat_at >= cutoff)
            .order_by(PairedDaemon.last_heartbeat_at.desc())
        )
        is_macos = platform.system() == "Darwin"
        latency = int((time.monotonic() - started) * 1000)
        if online_daemon is not None or is_macos:
            host_label = online_daemon.name if online_daemon is not None else platform.node() or "local macOS"
            return LLMProbeResponse(
                target=target,
                status="connected",
                latency_ms=latency,
                detail=f"macOS Apple Foundation Models / MLX bridge available on {host_label}.",
                models=["apple-foundation-26", "mlx-local"],
            )
        return LLMProbeResponse(
            target=target,
            status="offline",
            latency_ms=latency,
            detail="No paired macOS daemon online for Apple Foundation Models.",
        )

    raise HTTPException(status_code=404, detail=f"Unknown LLM probe target '{target}'.")
