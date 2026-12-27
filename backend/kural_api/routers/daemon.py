"""Mac M4 Pro daemon pairing, heartbeat, status, and outbound WebSocket hub router."""

from __future__ import annotations

import contextlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from kural_api.deps import get_app_settings, get_db_session, hash_secret_token, require_scope
from kural_api.render_worker import _load_chapters
from kural_core.config import AppSettings
from kural_core.models import DaemonPairToken, PairedDaemon, RenderJob, User, Video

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

    async def broadcast(self, payload: dict[str, Any]) -> int:
        delivered = 0
        for daemon_id in list(self._connections.keys()):
            if await self.send_json(daemon_id, payload):
                delivered += 1
        return delivered


async def _promote_waiting_jobs(
    session: AsyncSession,
    daemon_hub: DaemonHub | None,
) -> list[str]:
    """Promote ``waiting_daemon`` jobs to ``queued`` and notify connected daemons (never run on server)."""
    waiting = list(
        (await session.scalars(select(RenderJob).where(RenderJob.status == "waiting_daemon"))).all()
    )
    promoted_ids: list[str] = []
    for job in waiting:
        job.status = "queued"
        promoted_ids.append(job.id)
    if promoted_ids:
        await session.commit()
        if daemon_hub is not None and daemon_hub.is_online():
            await daemon_hub.broadcast({"type": "job_available", "job_ids": promoted_ids})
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
    user: User = Depends(require_scope("admin")),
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

    # Atomic conditional redemption prevents concurrent pairing requests from reusing one token.
    # Use synchronize_session=False so SQLite offset-naive datetimes are compared purely in SQL.
    redeem_result = await session.execute(
        update(DaemonPairToken)
        .where(
            DaemonPairToken.id == row.id,
            DaemonPairToken.redeemed_at.is_(None),
            DaemonPairToken.expires_at >= now,
        )
        .values(redeemed_at=now)
        .execution_options(synchronize_session=False)
    )
    if redeem_result.rowcount != 1:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Pairing token already redeemed or expired.")

    hmac_secret = f"kural_dsec_{secrets.token_urlsafe(32)}"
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

    daemon_hub: DaemonHub | None = getattr(request.app.state, "daemon_hub", None)
    promoted = await _promote_waiting_jobs(session, daemon_hub)
    return DaemonHeartbeatResponse(ok=True, promoted_jobs=len(promoted), server_time=now)


@router.post("/api/daemon/jobs/claim")
async def claim_daemon_job(
    x_kural_daemon_id: str | None = Header(default=None),
    x_kural_daemon_secret: str | None = Header(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> Any:
    daemon = await _verify_daemon_secret(session, x_kural_daemon_id, x_kural_daemon_secret)
    if daemon is None:
        raise HTTPException(status_code=401, detail="Invalid daemon credentials.")

    candidates = list(
        (
            await session.scalars(
                select(RenderJob)
                .where(
                    RenderJob.compute_target == "local_daemon",
                    RenderJob.status == "queued",
                )
                .order_by(RenderJob.created_at.asc())
                .limit(5)
            )
        ).all()
    )
    claimed_job: RenderJob | None = None
    claimed_video: Video | None = None
    claimed_chapters: list[dict[str, Any]] = []
    for cand in candidates:
        # Load video & chapters before claiming so failures never leave the job stuck in running.
        video = await session.get(Video, cand.video_id)
        if video is None:
            await session.execute(
                update(RenderJob)
                .where(RenderJob.id == cand.id, RenderJob.status == "queued")
                .values(
                    status="failed",
                    error_message="Associated video not found.",
                    completed_at=datetime.now(UTC),
                )
                .execution_options(synchronize_session=False)
            )
            await session.commit()
            continue
        chapters = await _load_chapters(session, video.id)
        merged_params = dict(cand.params_json or {})
        merged_params["claimed_at"] = datetime.now(UTC).isoformat()
        res = await session.execute(
            update(RenderJob)
            .where(RenderJob.id == cand.id, RenderJob.status == "queued")
            .values(status="running", progress_pct=10, params_json=merged_params)
            .execution_options(synchronize_session=False)
        )
        if res.rowcount == 1:
            await session.commit()
            claimed_job = cand
            claimed_video = video
            claimed_chapters = [c.model_dump() for c in chapters]
            break

    if claimed_job is None or claimed_video is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return {
        "job_id": claimed_job.id,
        "video_id": claimed_video.id,
        "source_url": claimed_video.source_url,
        "title": claimed_video.title,
        "job_type": claimed_job.job_type,
        "params_json": dict(claimed_job.params_json or {}),
        "chapters": claimed_chapters,
    }


@router.post("/api/daemon/jobs/{job_id}/complete")
async def complete_daemon_job(
    job_id: str,
    status_val: str = Form(..., alias="status"),
    duration_ms: int | None = Form(default=None),
    time_map_json: str | None = Form(default=None),
    encoder_used: str | None = Form(default=None),
    lufs_integrated: float | None = Form(default=None),
    error_message: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    x_kural_daemon_id: str | None = Header(default=None),
    x_kural_daemon_secret: str | None = Header(default=None),
    session: AsyncSession = Depends(get_db_session),
    settings: AppSettings = Depends(get_app_settings),
) -> dict[str, Any]:
    daemon = await _verify_daemon_secret(session, x_kural_daemon_id, x_kural_daemon_secret)
    if daemon is None:
        raise HTTPException(status_code=401, detail="Invalid daemon credentials.")
    if status_val not in {"completed", "failed"}:
        raise HTTPException(status_code=422, detail="status must be 'completed' or 'failed'.")

    job = await session.get(RenderJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Render job '{job_id}' not found.")
    if job.compute_target != "local_daemon":
        raise HTTPException(status_code=409, detail="Job is not targeted to local_daemon.")
    if job.status in {"cancelled", "completed"}:
        return {"ok": True, "job_id": job.id, "status": job.status}

    now = datetime.now(UTC)
    if status_val == "failed":
        upd = await session.execute(
            update(RenderJob)
            .where(
                RenderJob.id == job.id,
                RenderJob.status.notin_(["cancelled", "completed"]),
            )
            .values(
                status="failed",
                error_message=(error_message or "Daemon render failed.")[:500],
                completed_at=now,
            )
            .execution_options(synchronize_session=False)
        )
        await session.commit()
        if upd.rowcount != 1:
            current = await session.get(RenderJob, job.id, populate_existing=True)
            return {
                "ok": True,
                "job_id": job.id,
                "status": current.status if current is not None else job.status,
            }
        return {"ok": True, "job_id": job.id, "status": "failed"}

    if file is None:
        raise HTTPException(status_code=422, detail="Artifact file is required when status='completed'.")

    renders_dir = settings.media_path / "renders"
    renders_dir.mkdir(parents=True, exist_ok=True)
    prev_status = job.status
    ext = "mp4" if job.job_type == "pace_mp4" else "m4a"
    rel_out = f"renders/{job.id}-{secrets.token_hex(6)}.{ext}"
    abs_out = (settings.media_path / rel_out).resolve()
    if not abs_out.is_relative_to(settings.media_path.resolve()):
        raise HTTPException(status_code=400, detail="Invalid job artifact path.")

    byte_count = 0
    try:
        with abs_out.open("wb") as fh:
            while True:
                chunk = await file.read(65_536)
                if not chunk:
                    break
                byte_count += len(chunk)
                fh.write(chunk)
    except Exception:
        with contextlib.suppress(OSError):
            abs_out.unlink(missing_ok=True)
        raise

    parsed_time_map = None
    if time_map_json:
        try:
            loaded = json.loads(time_map_json)
            if isinstance(loaded, list):
                parsed_time_map = loaded
        except json.JSONDecodeError:
            parsed_time_map = None

    merged_params = dict(job.params_json or {})
    if encoder_used:
        merged_params["encoder_used"] = encoder_used
    if lufs_integrated is not None:
        merged_params["lufs_integrated"] = lufs_integrated
    values: dict[str, Any] = {
        "status": "completed",
        "progress_pct": 100,
        "output_path": rel_out,
        "output_bytes": byte_count,
        "params_json": merged_params,
        "completed_at": now,
    }
    if duration_ms is not None and duration_ms > 0:
        values["output_duration_sec"] = max(1, int(round(duration_ms / 1000.0)))
    if parsed_time_map is not None:
        values["time_map_json"] = parsed_time_map

    # Conditional write guarantees a concurrent cancel or prior completion is never overwritten.
    try:
        upd = await session.execute(
            update(RenderJob)
            .where(
                RenderJob.id == job.id,
                RenderJob.status.notin_(["cancelled", "completed"]),
            )
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        if upd.rowcount != 1:
            await session.rollback()
            with contextlib.suppress(OSError):
                abs_out.unlink(missing_ok=True)
            current = await session.get(RenderJob, job_id, populate_existing=True)
            return {
                "ok": True,
                "job_id": job_id,
                "status": current.status if current is not None else prev_status,
            }
        await session.commit()
    except Exception:
        await session.rollback()
        with contextlib.suppress(OSError):
            abs_out.unlink(missing_ok=True)
        raise

    return {
        "ok": True,
        "job_id": job.id,
        "status": "completed",
        "output_path": rel_out,
        "output_bytes": byte_count,
    }


@router.get("/api/daemon/status", response_model=DaemonStatusResponse)
async def get_daemon_status(
    request: Request,
    _user: User = Depends(require_scope("read")),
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

    async with session_factory() as session:
        daemon = await _verify_daemon_secret(session, daemon_id, secret)
        if daemon is None:
            await websocket.close(code=4401)
            return
        daemon.last_heartbeat_at = datetime.now(UTC)
        await session.commit()
        promoted = await _promote_waiting_jobs(session, daemon_hub)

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
                    promoted = await _promote_waiting_jobs(session, daemon_hub)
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
