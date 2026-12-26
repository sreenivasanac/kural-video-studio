"""Mac M4 Pro daemon pairing, heartbeat, status, and outbound WebSocket hub router."""

from __future__ import annotations

import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Request,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from kural_api.deps import get_current_user, get_db_session, hash_secret_token
from kural_core.models import DaemonPairToken, PairedDaemon, RenderJob, User

router = APIRouter(tags=["daemon"])

DAEMON_ONLINE_WINDOW_SEC = 45


class DaemonStatusResponse(BaseModel):
    online: bool
    hostname: str | None = None
    tailscale_url: str | None = None
    last_heartbeat_at: datetime | None = None
    capabilities: list[str] = []


class DaemonPairTokenResponse(BaseModel):
    token: str
    expires_at: datetime
    command: str


class DaemonPairRequest(BaseModel):
    token: str = Field(..., min_length=8)
    name: str = Field(..., min_length=1, max_length=120)
    tailscale_host: str | None = Field(default=None, max_length=255)
    public_key: str | None = None
    capabilities: list[str] = Field(default_factory=list)


class DaemonPairResponse(BaseModel):
    daemon_id: str
    name: str
    hmac_secret: str
    ws_path: str = "/api/daemon/ws"


class DaemonHeartbeatRequest(BaseModel):
    tailscale_host: str | None = None
    capabilities: list[str] = Field(default_factory=list)


class DaemonHeartbeatResponse(BaseModel):
    ok: bool = True
    promoted_jobs: int = 0
    server_time: datetime


def _extract_capabilities(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(c) for c in raw]
    if isinstance(raw, dict):
        items = raw.get("capabilities") or raw.get("items") or []
        if isinstance(items, list):
            return [str(c) for c in items]
        return [str(k) for k, v in raw.items() if v]
    return []


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


class DaemonHub:
    """Tracks live outbound WebSocket connections from paired Mac daemons."""

    def __init__(self) -> None:
        self._connections: dict[str, WebSocket] = {}

    def register(self, daemon_id: str, ws: WebSocket) -> None:
        self._connections[daemon_id] = ws

    def unregister(self, daemon_id: str, ws: WebSocket | None = None) -> None:
        if ws is None or self._connections.get(daemon_id) is ws:
            self._connections.pop(daemon_id, None)

    def is_online(self) -> bool:
        return bool(self._connections)

    def online_count(self) -> int:
        return len(self._connections)

    async def send_json(self, daemon_id: str, payload: dict[str, Any]) -> bool:
        ws = self._connections.get(daemon_id)
        if ws is None:
            return False
        try:
            await ws.send_json(payload)
            return True
        except Exception:  # noqa: BLE001
            self.unregister(daemon_id, ws)
            return False


async def _promote_waiting_jobs(
    session: AsyncSession,
    render_worker: Any | None,
    *,
    auto_download: bool = True,
) -> list[str]:
    waiting = list(
        (await session.scalars(select(RenderJob).where(RenderJob.status == "waiting_daemon"))).all()
    )
    promoted_ids: list[str] = []
    for job in waiting:
        job.status = "queued"
        promoted_ids.append(job.id)
    if promoted_ids:
        await session.commit()
        if render_worker is not None and auto_download:
            for jid in promoted_ids:
                render_worker.enqueue(jid)
    return promoted_ids


async def _verify_daemon_secret(
    session: AsyncSession, daemon_id: str | None, secret: str | None
) -> PairedDaemon | None:
    if not daemon_id or not secret:
        return None
    daemon = await session.get(PairedDaemon, daemon_id)
    if daemon is None:
        return None
    candidate_hash = hash_secret_token(secret)
    if not hmac.compare_digest(daemon.hmac_secret_hash, candidate_hash):
        return None
    return daemon


@router.post("/api/daemon/pair-token", response_model=DaemonPairTokenResponse)
async def create_daemon_pair_token(
    request: Request,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> DaemonPairTokenResponse:
    token = f"kural_pair_{secrets.token_urlsafe(24)}"
    expires_at = datetime.now(UTC) + timedelta(minutes=10)
    session.add(
        DaemonPairToken(
            user_id=user.id,
            token_hash=hash_secret_token(token),
            expires_at=expires_at,
        )
    )
    await session.commit()
    server_url = str(request.base_url).rstrip("/")
    return DaemonPairTokenResponse(
        token=token,
        expires_at=expires_at,
        command=f"uv run kural-daemon pair --server {server_url} --token {token}",
    )


@router.post("/api/daemon/pair", response_model=DaemonPairResponse, status_code=status.HTTP_201_CREATED)
async def pair_daemon(
    payload: DaemonPairRequest,
    session: AsyncSession = Depends(get_db_session),
) -> DaemonPairResponse:
    now = datetime.now(UTC)
    tok_hash = hash_secret_token(payload.token)
    row = await session.scalar(
        select(DaemonPairToken).where(DaemonPairToken.token_hash == tok_hash)
    )
    if row is None:
        raise HTTPException(status_code=401, detail="Invalid pairing token.")
    if row.redeemed_at is not None:
        raise HTTPException(status_code=409, detail="Pairing token already redeemed.")
    exp = _ensure_utc(row.expires_at)
    if exp is None or now > exp:
        raise HTTPException(status_code=401, detail="Pairing token expired.")

    hmac_secret = f"kural_dsec_{secrets.token_urlsafe(32)}"
    row.redeemed_at = now
    daemon = PairedDaemon(
        name=payload.name,
        tailscale_host=payload.tailscale_host,
        public_key=payload.public_key,
        hmac_secret_hash=hash_secret_token(hmac_secret),
        capabilities_json={"capabilities": list(payload.capabilities)},
        last_heartbeat_at=now,
    )
    session.add(daemon)
    await session.commit()
    await session.refresh(daemon)

    return DaemonPairResponse(
        daemon_id=daemon.id,
        name=daemon.name,
        hmac_secret=hmac_secret,
        ws_path="/api/daemon/ws",
    )


@router.post("/api/daemon/heartbeat", response_model=DaemonHeartbeatResponse)
async def daemon_heartbeat(
    payload: DaemonHeartbeatRequest,
    request: Request,
    x_kural_daemon_id: str | None = Header(default=None),
    x_kural_daemon_secret: str | None = Header(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> DaemonHeartbeatResponse:
    daemon = await _verify_daemon_secret(session, x_kural_daemon_id, x_kural_daemon_secret)
    if daemon is None:
        raise HTTPException(status_code=401, detail="Invalid daemon credentials.")

    now = datetime.now(UTC)
    daemon.last_heartbeat_at = now
    if payload.tailscale_host is not None:
        daemon.tailscale_host = payload.tailscale_host
    if payload.capabilities:
        daemon.capabilities_json = {"capabilities": list(payload.capabilities)}
    await session.commit()

    render_worker = getattr(request.app.state, "render_worker", None)
    cfg = getattr(request.app.state, "settings", None)
    auto_dl = bool(getattr(cfg, "kural_auto_render_download", True))
    promoted = await _promote_waiting_jobs(session, render_worker, auto_download=auto_dl)
    return DaemonHeartbeatResponse(ok=True, promoted_jobs=len(promoted), server_time=now)


@router.get("/api/daemon/status", response_model=DaemonStatusResponse)
async def get_daemon_status(
    request: Request,
    _user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> DaemonStatusResponse:
    daemon = await session.scalar(
        select(PairedDaemon).order_by(PairedDaemon.last_heartbeat_at.desc())
    )
    daemon_hub: DaemonHub | None = getattr(request.app.state, "daemon_hub", None)
    if daemon is None:
        return DaemonStatusResponse(
            online=bool(daemon_hub and daemon_hub.is_online()),
            hostname=None,
            tailscale_url=None,
            last_heartbeat_at=None,
            capabilities=[],
        )
    cutoff = datetime.now(UTC) - timedelta(seconds=DAEMON_ONLINE_WINDOW_SEC)
    hb_utc = _ensure_utc(daemon.last_heartbeat_at)
    online = bool(
        (hb_utc is not None and hb_utc >= cutoff)
        or (daemon_hub is not None and daemon_hub.is_online())
    )
    return DaemonStatusResponse(
        online=online,
        hostname=daemon.name,
        tailscale_url=daemon.tailscale_host,
        last_heartbeat_at=hb_utc,
        capabilities=_extract_capabilities(daemon.capabilities_json),
    )


@router.websocket("/api/daemon/ws")
async def daemon_websocket(websocket: WebSocket) -> None:
    await websocket.accept()
    session_factory = websocket.app.state.session_factory
    daemon_hub: DaemonHub = websocket.app.state.daemon_hub
    render_worker = getattr(websocket.app.state, "render_worker", None)

    daemon_id = websocket.headers.get("x-kural-daemon-id")
    secret = websocket.headers.get("x-kural-daemon-secret")
    if not daemon_id or not secret:
        try:
            raw_auth = await websocket.receive_text()
            msg = json.loads(raw_auth)
            if msg.get("type") != "auth":
                await websocket.close(code=4401)
                return
            daemon_id = str(msg.get("daemon_id") or "")
            secret = str(msg.get("secret") or "")
        except Exception:  # noqa: BLE001
            await websocket.close(code=4401)
            return

    cfg = getattr(websocket.app.state, "settings", None)
    auto_dl = bool(getattr(cfg, "kural_auto_render_download", True))
    async with session_factory() as session:
        daemon = await _verify_daemon_secret(session, daemon_id, secret)
        if daemon is None:
            await websocket.close(code=4401)
            return
        daemon.last_heartbeat_at = datetime.now(UTC)
        await session.commit()
        promoted = await _promote_waiting_jobs(session, render_worker, auto_download=auto_dl)

    daemon_hub.register(daemon_id, websocket)
    await websocket.send_json({"type": "ready", "daemon_id": daemon_id, "promoted_jobs": promoted})

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            mtype = msg.get("type")
            if mtype == "heartbeat":
                caps = msg.get("capabilities")
                async with session_factory() as session:
                    row = await session.get(PairedDaemon, daemon_id)
                    if row is not None:
                        row.last_heartbeat_at = datetime.now(UTC)
                        if isinstance(caps, list) and caps:
                            row.capabilities_json = {"capabilities": [str(c) for c in caps]}
                        await session.commit()
                    promoted = await _promote_waiting_jobs(
                        session, render_worker, auto_download=auto_dl
                    )
                await websocket.send_json({"type": "ack", "promoted_jobs": promoted})
            elif mtype == "job_progress" and msg.get("job_id"):
                async with session_factory() as session:
                    job = await session.get(RenderJob, str(msg["job_id"]))
                    if job is not None and job.status not in {"cancelled", "completed"}:
                        job.status = "running"
                        job.progress_pct = max(0, min(100, int(msg.get("progress_pct", job.progress_pct))))
                        await session.commit()
    except WebSocketDisconnect:
        pass
    finally:
        daemon_hub.unregister(daemon_id, websocket)
