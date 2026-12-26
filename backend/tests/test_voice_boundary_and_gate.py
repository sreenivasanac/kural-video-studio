"""Tests for kural_voice hard isolation boundary, DB CHECK constraint, and 30 s preview gate."""

from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from kural_core.models import Video, VoiceJob
from kural_voice import create_standalone_app, estimate_voice_cost


def test_kural_voice_ast_import_boundary() -> None:
    """Hard boundary check: every file in kural_voice/ imports ONLY kural_core.contracts."""
    voice_dir = Path(__file__).resolve().parent.parent / "kural_voice"
    py_files = sorted(voice_dir.rglob("*.py"))
    assert len(py_files) >= 4

    forbidden_prefixes = (
        "kural_api",
        "kural_pacing",
        "kural_daemon",
        "sqlalchemy",
        "alembic",
        "aiosqlite",
    )

    for py_file in py_files:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    mod = alias.name
                    assert not mod.startswith(forbidden_prefixes), (
                        f"Forbidden import '{mod}' in {py_file.name}"
                    )
                    if mod.startswith("kural_core"):
                        assert mod == "kural_core.contracts", (
                            f"kural_voice may ONLY import kural_core.contracts, found '{mod}' in {py_file.name}"
                        )
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert not mod.startswith(forbidden_prefixes), (
                    f"Forbidden from-import '{mod}' in {py_file.name}"
                )
                if mod.startswith("kural_core"):
                    assert mod == "kural_core.contracts", (
                        f"kural_voice may ONLY import kural_core.contracts, found '{mod}' in {py_file.name}"
                    )


@pytest.mark.parametrize(
    ("audio_provider", "lipsync_provider"),
    [
        ("elevenlabs_vc_v2", None),
        ("krisp_ac", None),
        ("sarvam_dub", None),
        ("fish_s2_pro", None),
        ("elevenlabs_vc_v2", "musetalk_1_5"),
        ("elevenlabs_vc_v2", "heygen"),
    ],
)
def test_voice_cost_estimators_all_providers(
    audio_provider: str, lipsync_provider: str | None
) -> None:
    est = estimate_voice_cost(
        audio_provider=audio_provider,
        duration_sec=600,
        lipsync_provider=lipsync_provider,
        talking_head_ratio=0.5,
    )
    assert est.estimated_cost_micros > 0
    if lipsync_provider is None:
        assert est.category == "voice_audio"
    else:
        assert est.category == "voice_lipsync"
        assert est.breakdown["lipsync_cost_micros"] > 0


@pytest.mark.asyncio
async def test_sqlite_check_constraint_blocks_unpreviewed_or_unconfirmed_voice_jobs(
    db_session: AsyncSession,
) -> None:
    """DB-level CHECK constraint must reject confirmed_queued/running/completed without preview+confirm."""
    video = Video(
        source_platform="youtube",
        source_id="voiceChk001",
        source_url="https://www.youtube.com/watch?v=voiceChk001",
        title="Voice CHECK Constraint Test",
        duration_sec=600,
        status="ready",
    )
    db_session.add(video)
    await db_session.commit()
    video_id = video.id

    # 1. Missing both preview_asset_path and confirmed_at
    for forbidden_status in ("confirmed_queued", "running", "completed"):
        bad_job = VoiceJob(
            video_id=video_id,
            audio_provider="elevenlabs_vc_v2",
            range_start_ms=0,
            range_end_ms=600_000,
            status=forbidden_status,
            estimated_cost_micros=1_800_000,
            preview_asset_path=None,
            confirmed_at=None,
        )
        db_session.add(bad_job)
        with pytest.raises(IntegrityError):
            await db_session.commit()
        await db_session.rollback()

    # 2. Has preview_asset_path but missing confirmed_at -> STILL rejected!
    missing_confirm = VoiceJob(
        video_id=video_id,
        audio_provider="elevenlabs_vc_v2",
        range_start_ms=0,
        range_end_ms=600_000,
        status="confirmed_queued",
        estimated_cost_micros=1_800_000,
        preview_asset_path="voice_previews/test.m4a",
        confirmed_at=None,
    )
    db_session.add(missing_confirm)
    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()

    # 3. Has BOTH preview_asset_path and confirmed_at -> allowed
    valid_job = VoiceJob(
        video_id=video_id,
        audio_provider="elevenlabs_vc_v2",
        range_start_ms=0,
        range_end_ms=600_000,
        status="confirmed_queued",
        estimated_cost_micros=1_800_000,
        preview_asset_path="voice_previews/test.m4a",
        confirmed_at=datetime.now(UTC),
    )
    db_session.add(valid_job)
    await db_session.commit()
    assert valid_job.status == "confirmed_queued"


@pytest.mark.asyncio
async def test_voice_api_preview_confirm_gate_security_and_standalone_app() -> None:
    """Standalone kural_voice app boots cleanly and strictly enforces 30 s preview + token gate."""
    standalone = create_standalone_app()
    transport = ASGITransport(app=standalone)
    async with AsyncClient(transport=transport, base_url="http://voice-standalone") as client:
        # Health & providers
        health = await client.get("/health")
        assert health.status_code == 200
        assert health.json()["service"] == "kural_voice"

        providers = await client.get("/api/voice/providers")
        assert providers.status_code == 200
        audio_ids = {p["id"] for p in providers.json()["audio_providers"]}
        lipsync_ids = {p["id"] for p in providers.json()["lipsync_providers"]}
        assert {"elevenlabs_vc_v2", "krisp_ac", "sarvam_dub", "fish_s2_pro"} <= audio_ids
        assert {"musetalk_1_5", "heygen"} <= lipsync_ids

        # 1. Generate mandatory 30s preview
        prev_resp = await client.post(
            "/api/voice/jobs/preview",
            json={
                "video_id": "vid_standalone_1",
                "audio_provider": "elevenlabs_vc_v2",
                "lipsync_provider": "musetalk_1_5",
                "range_start_ms": 0,
                "range_end_ms": 600_000,
                "preview_duration_sec": 30,
            },
        )
        assert prev_resp.status_code == 201, prev_resp.text
        prev_data = prev_resp.json()
        job_id = prev_data["job"]["id"]
        token = prev_data["confirmation_token"]
        est_full = prev_data["estimated_full_cost_micros"]
        assert prev_data["job"]["status"] == "awaiting_confirmation"
        assert prev_data["job"]["preview_asset_path"] is not None

        # 2. Tampered token -> 403 Forbidden
        bad_tok = await client.post(
            f"/api/voice/jobs/{job_id}/confirm",
            json={
                "confirmation_token": "kural_vc_tampered_token_value.00000000000000000000000000000000",
                "approved_max_cost_micros": est_full,
            },
        )
        assert bad_tok.status_code == 403

        # 3. Approved cost below estimate -> 409 Conflict
        low_cap = await client.post(
            f"/api/voice/jobs/{job_id}/confirm",
            json={
                "confirmation_token": token,
                "approved_max_cost_micros": max(0, est_full - 1),
            },
        )
        assert low_cap.status_code == 409

        # 4. Expired token -> 403 Forbidden
        deps = standalone.state.voice_deps
        stored = await deps.jobs.get_voice_job(job_id)
        await deps.jobs.update_voice_job(
            stored.model_copy(update={"confirmation_expires_at": datetime.now(UTC) - timedelta(minutes=1)})
        )
        expired_resp = await client.post(
            f"/api/voice/jobs/{job_id}/confirm",
            json={"confirmation_token": token, "approved_max_cost_micros": est_full},
        )
        assert expired_resp.status_code == 403

        # Restore future expiry, but remove preview asset from storage -> 409 Conflict
        await deps.jobs.update_voice_job(
            stored.model_copy(update={"confirmation_expires_at": datetime.now(UTC) + timedelta(minutes=10)})
        )
        saved_bytes = deps.storage.assets.pop(stored.preview_asset_path)
        no_preview_resp = await client.post(
            f"/api/voice/jobs/{job_id}/confirm",
            json={"confirmation_token": token, "approved_max_cost_micros": est_full},
        )
        assert no_preview_resp.status_code == 409

        # 5. Restore preview asset -> valid confirmation succeeds (200) and transitions to confirmed_queued
        deps.storage.assets[stored.preview_asset_path] = saved_bytes
        ok_resp = await client.post(
            f"/api/voice/jobs/{job_id}/confirm",
            json={"confirmation_token": token, "approved_max_cost_micros": est_full},
        )
        assert ok_resp.status_code == 200, ok_resp.text
        confirmed = ok_resp.json()
        assert confirmed["status"] == "confirmed_queued"
        assert confirmed["confirmed_at"] is not None

        # 6. Replaying the burned token fails (409)
        replay = await client.post(
            f"/api/voice/jobs/{job_id}/confirm",
            json={"confirmation_token": token, "approved_max_cost_micros": est_full},
        )
        assert replay.status_code == 409
