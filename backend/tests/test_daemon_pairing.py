"""Tests for Mac daemon pairing, heartbeat, waiting_daemon promotion, range streaming, and launchd."""

from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from kural_api.render_worker import RenderWorker, decide_compute_routing
from kural_core.config import AppSettings
from kural_core.db import create_engine_and_sessionmaker
from kural_core.models import RenderJob, Video
from kural_daemon.cli import collect_daemon_health
from kural_daemon.cli import main as daemon_main
from kural_daemon.worker import render_launchd_plist, start_local_health_server


def test_decide_compute_routing() -> None:
    assert decide_compute_routing("pace_mp4", "local_daemon", daemon_online=False) == (
        "local_daemon",
        "waiting_daemon",
    )
    assert decide_compute_routing("pace_mp4", "local_daemon", daemon_online=True) == (
        "local_daemon",
        "queued",
    )
    assert decide_compute_routing("car_m4a", "local_daemon", daemon_online=False) == (
        "hetzner_cpu",
        "queued",
    )
    assert decide_compute_routing("car_m4a", "local_daemon", daemon_online=True) == (
        "local_daemon",
        "queued",
    )


@pytest.mark.asyncio
async def test_daemon_pair_heartbeat_promote_and_apple_fm_probe(
    authed_client: AsyncClient,
) -> None:
    # 1. Owner mints a one-time pairing token
    tok_resp = await authed_client.post("/api/daemon/pair-token")
    assert tok_resp.status_code == 200
    token = tok_resp.json()["token"]

    # 2. Invalid token fails with 401
    bad_pair = await authed_client.post(
        "/api/daemon/pair",
        json={"token": "kural_pair_invalid_12345", "name": "Bad Mac"},
    )
    assert bad_pair.status_code == 401

    # 3. Create a pace_mp4 render while daemon is offline -> waiting_daemon
    seeded = (await authed_client.post("/api/videos/demo-seed")).json()
    vid_id = seeded[0]["id"]
    rj = await authed_client.post(
        f"/api/videos/{vid_id}/render",
        json={"job_type": "pace_mp4", "compute_target": "local_daemon"},
    )
    assert rj.status_code == 202
    assert rj.json()["status"] == "waiting_daemon"
    job_id = rj.json()["id"]

    # 4. Pair daemon cleanly
    pair = await authed_client.post(
        "/api/daemon/pair",
        json={
            "token": token,
            "name": "sreenivasans-macbook-pro",
            "tailscale_host": "sreenivasans-macbook-pro.tail4ce503.ts.net",
            "capabilities": ["ffmpeg", "h264_videotoolbox", "pysilero_vad"],
        },
    )
    assert pair.status_code == 201, pair.text
    daemon_id = pair.json()["daemon_id"]
    hmac_secret = pair.json()["hmac_secret"]

    # Double-redeem rejected with 409
    dup = await authed_client.post(
        "/api/daemon/pair",
        json={"token": token, "name": "Replay Mac"},
    )
    assert dup.status_code == 409

    # 5. Daemon status maps name -> hostname & tailscale_host -> tailscale_url
    st = await authed_client.get("/api/daemon/status")
    assert st.status_code == 200
    assert st.json()["online"] is True
    assert st.json()["hostname"] == "sreenivasans-macbook-pro"
    assert st.json()["tailscale_url"] == "sreenivasans-macbook-pro.tail4ce503.ts.net"
    assert "h264_videotoolbox" in st.json()["capabilities"]

    # 6. Regression test: apple_fm probe must not crash on PairedDaemon.hostname
    apple = await authed_client.get("/api/health/llm/apple_fm")
    assert apple.status_code == 200
    assert "sreenivasans-macbook-pro" in apple.json()["detail"]

    # 7. Heartbeat auth check & waiting_daemon promotion
    bad_hb = await authed_client.post(
        "/api/daemon/heartbeat",
        json={"capabilities": ["ffmpeg"]},
        headers={"X-Kural-Daemon-Id": daemon_id, "X-Kural-Daemon-Secret": "wrong"},
    )
    assert bad_hb.status_code == 401

    hb = await authed_client.post(
        "/api/daemon/heartbeat",
        json={"capabilities": ["ffmpeg", "h264_videotoolbox"]},
        headers={"X-Kural-Daemon-Id": daemon_id, "X-Kural-Daemon-Secret": hmac_secret},
    )
    assert hb.status_code == 200
    assert hb.json()["promoted_jobs"] == 1

    promoted_job = await authed_client.get(f"/api/jobs/{job_id}")
    assert promoted_job.status_code == 200
    assert promoted_job.json()["status"] == "queued"

    # 8. Atomic daemon claim -> second claim returns 204 -> complete uploads artifact -> HTTP 206
    headers = {"X-Kural-Daemon-Id": daemon_id, "X-Kural-Daemon-Secret": hmac_secret}
    claimed = await authed_client.post("/api/daemon/jobs/claim", headers=headers)
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["job_id"] == job_id

    empty_claim = await authed_client.post("/api/daemon/jobs/claim", headers=headers)
    assert empty_claim.status_code == 204

    fake_mp4 = b"\x00\x00\x00\x18ftypmp42" + b"A" * 200
    done = await authed_client.post(
        f"/api/daemon/jobs/{job_id}/complete",
        headers=headers,
        data={
            "status": "completed",
            "duration_ms": "4000",
            "encoder_used": "h264_videotoolbox",
            "time_map_json": json.dumps([[0, 0], [5000, 4000]]),
        },
        files={"file": ("paced.mp4", fake_mp4, "video/mp4")},
    )
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "completed"

    media = await authed_client.get(
        f"/api/renders/{job_id}/media", headers={"Range": "bytes=0-31"}
    )
    assert media.status_code == 206
    assert len(media.content) == 32

    # Late failure report after successful completion must never overwrite completed status
    late_fail = await authed_client.post(
        f"/api/daemon/jobs/{job_id}/complete",
        headers=headers,
        data={"status": "failed", "error_message": "Late network drop"},
    )
    assert late_fail.status_code == 200
    assert late_fail.json()["status"] == "completed"
    still_done = await authed_client.get(f"/api/jobs/{job_id}")
    assert still_done.status_code == 200
    assert still_done.json()["status"] == "completed"


@pytest.mark.asyncio
async def test_render_worker_and_http_206_range_streaming(
    authed_client: AsyncClient,
    test_settings: AppSettings,
    tmp_path: Path,
) -> None:
    # Synthesize a 4-second WAV cached locally inside media_cache
    audio_dir = test_settings.media_path / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    wav_path = audio_dir / "range_src.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=16000:cl=mono:d=2",
            "-filter_complex",
            "[0:a][1:a]concat=n=2:v=0:a=1[a]",
            "-map",
            "[a]",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(wav_path),
        ],
        check=True,
        capture_output=True,
    )

    seeded = (await authed_client.post("/api/videos/demo-seed")).json()
    vid_id = seeded[0]["id"]

    # Attach cached audio path and execute RenderWorker directly against test DB
    engine, session_factory = create_engine_and_sessionmaker(test_settings.kural_db_url)
    try:
        async with session_factory() as session:
            v = await session.get(Video, vid_id)
            assert v is not None
            v.media_cache_json = {"local_path": str(wav_path)}
            job = RenderJob(
                video_id=vid_id,
                job_type="car_m4a",
                compute_target="hetzner_cpu",
                params_json={"pacing": {"base_speed": 1.25, "pause_floor_ms": 250, "silence_speed": 3.0}},
                status="queued",
                in_rss_feed=True,
            )
            session.add(job)
            await session.commit()
            job_id = job.id

        worker = RenderWorker(session_factory, test_settings)
        await worker.execute_job(job_id)

        async with session_factory() as session:
            done: AsyncSession | RenderJob | None = await session.get(RenderJob, job_id)
            assert isinstance(done, RenderJob)
            assert done.status == "completed", done.error_message
            assert done.output_path is not None
            assert done.output_bytes and done.output_bytes > 500
            total_bytes = done.output_bytes
    finally:
        await engine.dispose()

    # Authenticated /api/renders/{job_id}/media: HEAD, full 200, 206 partial, 416 out-of-range
    head_r = await authed_client.head(f"/api/renders/{job_id}/media")
    assert head_r.status_code == 200
    assert head_r.headers["accept-ranges"] == "bytes"
    assert int(head_r.headers["content-length"]) == total_bytes

    part_r = await authed_client.get(
        f"/api/renders/{job_id}/media", headers={"Range": "bytes=0-127"}
    )
    assert part_r.status_code == 206
    assert part_r.headers["content-range"] == f"bytes 0-127/{total_bytes}"
    assert len(part_r.content) == 128

    oob_r = await authed_client.get(
        f"/api/renders/{job_id}/media", headers={"Range": f"bytes={total_bytes + 100}-"}
    )
    assert oob_r.status_code == 416

    # Capability-URL RSS enclosure media: rotate token -> 206 partial, bad token -> 404
    rot = await authed_client.post("/api/auth/rss-token/rotate")
    rss_token = rot.json()["rss_token"]
    rss_part = await authed_client.get(
        f"/rss/{rss_token}/media/{job_id}.m4a", headers={"Range": "bytes=0-63"}
    )
    assert rss_part.status_code == 206
    assert len(rss_part.content) == 64

    bad_rss = await authed_client.get(f"/rss/bad-token/media/{job_id}.m4a")
    assert bad_rss.status_code == 404


@pytest.mark.asyncio
async def test_daemon_health_launchd_and_local_http_server(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    health = collect_daemon_health()
    assert "h264_videotoolbox" in health
    assert "pysilero_vad" in health
    assert daemon_main(["install-launchd", "--dry-run"]) == 0
    plist_out = capsys.readouterr().out
    assert "com.kural.daemon" in plist_out
    assert "KeepAlive" in plist_out

    plist_bytes = render_launchd_plist(
        python_bin="/usr/bin/python3", workdir=str(tmp_path), port=8742
    )
    assert b"com.kural.daemon" in plist_bytes

    # Spin up local health server on ephemeral port 0 and verify CORS + JSON response
    srv = await start_local_health_server(lambda: {"status": "ok", "service": "kural-daemon"}, port=0)
    port = srv.sockets[0].getsockname()[1]
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"http://127.0.0.1:{port}/api/health")
        assert resp.status_code == 200
        assert resp.headers["access-control-allow-origin"] == "*"
        assert json.loads(resp.text)["status"] == "ok"
    finally:
        srv.close()
        await asyncio.wait_for(srv.wait_closed(), timeout=2.0)
