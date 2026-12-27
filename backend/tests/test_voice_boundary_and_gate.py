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

        # 7. Asset streaming serves saved preview and rejects traversal attempts
        asset_ok = await client.get(prev_data["preview_url"])
        assert asset_ok.status_code == 200
        assert len(asset_ok.content) > 0

        traversal = await client.get("/api/voice/assets/..%2F..%2Fetc%2Fpasswd")
        assert traversal.status_code == 400
        backslash = await client.get("/api/voice/assets/foo\\bar.mp3")
        assert backslash.status_code == 400


@pytest.mark.asyncio
async def test_voice_provider_clients_and_confirmed_execution() -> None:
    """Verify all live kural_voice HTTP clients (mocked) and confirmed job execution."""
    import base64

    import httpx
    import respx

    from kural_core.contracts import MediaRef, VoiceServiceDeps
    from kural_voice.providers import TalkingHeadPreFilter, VoiceProviderDispatcher
    from kural_voice.service import VoiceConfirmRequest, VoicePreviewRequest, VoiceService
    from kural_voice.standalone import InMemoryCostLedger, InMemoryJobStore, InMemoryStorage

    wav_sample = b"RIFF_FAKE_WAV"
    with respx.mock(assert_all_called=True) as router:
        el_route = router.post(url__startswith="https://api.elevenlabs.io/v1/voice-changer/").mock(
            return_value=httpx.Response(200, content=b"ID3_MP3_EL")
        )
        router.post("https://api.sarvam.ai/text-to-speech").mock(
            return_value=httpx.Response(
                200,
                json={"audios": [base64.b64encode(wav_sample).decode("ascii")]},
            )
        )
        router.post("https://api.krisp.ai/v1/accent-conversion").mock(
            return_value=httpx.Response(200, content=b"RIFF_KRISP")
        )
        router.post("https://api.fish.audio/v1/tts").mock(
            return_value=httpx.Response(200, content=b"ID3_FISH")
        )
        router.post("https://kural-musetalk.modal.run/lipsync").mock(
            return_value=httpx.Response(200, content=b"MP4_MUSETALK")
        )
        router.post("https://api.heygen.com/v2/video_translate").mock(
            return_value=httpx.Response(200, json={"data": {"video_translate_id": "hg_job_1"}})
        )
        router.get("https://api.heygen.com/v2/video_translate/hg_job_1").mock(
            return_value=httpx.Response(
                200,
                json={"data": {"status": "completed", "url": "https://cdn.heygen.example/hg_job_1.mp4"}},
            )
        )
        router.get("https://cdn.heygen.example/hg_job_1.mp4").mock(
            return_value=httpx.Response(200, content=b"MP4_HEYGEN")
        )

        async with httpx.AsyncClient() as client:
            dispatcher = VoiceProviderDispatcher(
                {
                    "elevenlabs": "el-key",
                    "sarvam": "sv-key",
                    "krisp": "kr-key",
                    "fish": "fi-key",
                    "modal_token_id": "mid",
                    "modal_token_secret": "msec",
                    "heygen": "hg-key",
                },
                http_client=client,
            )
            el_b, el_ext, el_live = await dispatcher.synthesize_audio(
                "elevenlabs_vc_v2",
                job_id="j1",
                audio_bytes=b"AUDIO",
                filename="in.mp3",
                transcript_text="",
                language_code="en-IN",
                params={
                    "target_accent": "US",
                    "accent_strength": 70,
                    "melody_preservation": 80,
                    "cadence_preservation": 85,
                },
                is_preview=True,
            )
            assert (el_b, el_ext, el_live) == (b"ID3_MP3_EL", "mp3", True)
            el_body = el_route.calls[0].request.content.decode("utf-8", errors="ignore")
            assert "eleven_voice_changer_v2" in el_body
            assert 'name="voice_changer_mode"' in el_body
            assert 'name="accent_strength"' in el_body
            assert 'name="melody_strength"' in el_body
            assert 'name="cadence_strength"' in el_body
            assert 'name="target_accent"' in el_body
            assert "american" in el_body  # normalized from "US"
            assert "0.20" in el_body  # melody inverted from 80% preservation
            assert "0.15" in el_body  # cadence inverted from 85% preservation

            sv_b, sv_ext, sv_live = await dispatcher.synthesize_audio(
                "sarvam_dub",
                job_id="j2",
                audio_bytes=None,
                filename="in.mp3",
                transcript_text="Namaste world",
                language_code="hi-IN",
                params={},
                is_preview=False,
            )
            assert (sv_b, sv_ext, sv_live) == (wav_sample, "wav", True)

            kr_b, kr_ext, kr_live = await dispatcher.synthesize_audio(
                "krisp_ac",
                job_id="j3",
                audio_bytes=b"AUDIO",
                filename="in.mp3",
                transcript_text="",
                language_code="en-IN",
                params={},
                is_preview=False,
            )
            assert (kr_b, kr_ext, kr_live) == (b"RIFF_KRISP", "wav", True)

            fi_b, fi_ext, fi_live = await dispatcher.synthesize_audio(
                "fish_s2_pro",
                job_id="j4",
                audio_bytes=None,
                filename="in.mp3",
                transcript_text="Vanakkam friends",
                language_code="ta-IN",
                params={},
                is_preview=False,
            )
            assert (fi_b, fi_ext, fi_live) == (b"ID3_FISH", "mp3", True)

            ref = MediaRef(
                video_id="v1",
                remote_url="https://youtube.com/watch?v=abc",
                duration_sec=600,
            )
            assert TalkingHeadPreFilter.should_run_lipsync({"talking_head_ratio": 0.05}) is False
            mt_b, mt_ext, mt_live = await dispatcher.synthesize_lipsync(
                "musetalk_1_5",
                job_id="j5",
                audio_bytes=el_b,
                media_ref=ref,
                params={"talking_head_ratio": 0.6},
            )
            assert (mt_b, mt_ext, mt_live) == (b"MP4_MUSETALK", "mp4", True)

            # Unclipped HeyGen preview must refuse submitting full video URL
            with pytest.raises(RuntimeError, match="clipped_video_url"):
                await dispatcher.synthesize_lipsync(
                    "heygen",
                    job_id="j6_prev",
                    audio_bytes=el_b,
                    media_ref=ref,
                    params={"talking_head_ratio": 0.6},
                    is_preview=True,
                    requested_duration_sec=30.0,
                )

            hg_b, hg_ext, hg_live = await dispatcher.synthesize_lipsync(
                "heygen",
                job_id="j6",
                audio_bytes=el_b,
                media_ref=ref,
                params={
                    "talking_head_ratio": 0.6,
                    "clipped_video_url": "https://cdn.example/clip_30s.mp4",
                },
                is_preview=True,
                requested_duration_sec=30.0,
            )
            assert (hg_b, hg_ext, hg_live) == (b"MP4_HEYGEN", "mp4", True)

    # Full-text chunker must preserve complete text without truncation
    from kural_voice.providers import split_text_chunks

    long_text = " ".join(f"Sentence {i} explains Brahman." for i in range(120))
    chunks = split_text_chunks(long_text, 250)
    assert len(chunks) > 1
    assert all(len(c) <= 250 for c in chunks)
    assert " ".join(chunks) == long_text

    # Exact-multiple oversized token must not repeat preceding text
    exact_mult = "hello " + ("x" * 5000) + " ending"
    em_chunks = split_text_chunks(exact_mult, 2500)
    assert em_chunks == ["hello", "x" * 2500, "x" * 2500, "ending"]

    # Full preview -> concurrent confirm (CAS) -> execute_confirmed_job completes once
    import asyncio

    from kural_voice.service import VoiceGateError

    ledger = InMemoryCostLedger()
    deps = VoiceServiceDeps(
        cost_ledger=ledger,
        storage=InMemoryStorage(),
        jobs=InMemoryJobStore(),
        auto_execute_confirmed=False,
    )
    svc = VoiceService(deps)
    prev = await svc.create_preview(
        VoicePreviewRequest(
            video_id="v_exec",
            audio_provider="sarvam_dub",
            range_start_ms=0,
            range_end_ms=60_000,
        )
    )
    req_confirm = VoiceConfirmRequest(
        confirmation_token=prev.confirmation_token,
        approved_max_cost_micros=prev.estimated_full_cost_micros,
    )
    results = await asyncio.gather(
        svc.confirm_job(prev.job.id, req_confirm),
        svc.confirm_job(prev.job.id, req_confirm),
        return_exceptions=True,
    )
    ok_res = [r for r in results if not isinstance(r, BaseException)]
    err_res = [r for r in results if isinstance(r, VoiceGateError)]
    assert len(ok_res) == 1
    assert len(err_res) == 1
    confirmed = ok_res[0]
    assert confirmed.status == "confirmed_queued"

    done = await svc.execute_confirmed_job(confirmed.id)
    assert done is not None and done.status == "completed"
    assert done.output_asset_path is not None
    assert await deps.storage.asset_exists(done.output_asset_path)
    assert len(ledger.entries) == 2
    assert done.actual_cost_micros == sum(int(e["actual_cost_micros"]) for e in ledger.entries)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_voice_live_key_without_audio_fails_cleanly_and_assets_support_range() -> None:
    """Live ElevenLabs key with no cached audio must raise 422 (no fake bytes, zero spend); assets support 206 Range."""
    from kural_core.contracts import VoiceServiceDeps
    from kural_voice import create_standalone_app
    from kural_voice.service import VoiceGateError, VoicePreviewRequest, VoiceService
    from kural_voice.standalone import InMemoryCostLedger, InMemoryJobStore, InMemoryStorage

    ledger = InMemoryCostLedger()
    storage = InMemoryStorage()
    jobs = InMemoryJobStore()
    deps = VoiceServiceDeps(
        cost_ledger=ledger,
        storage=storage,
        jobs=jobs,
        provider_keys={"elevenlabs": "el-live-key"},
        auto_execute_confirmed=False,
    )
    svc = VoiceService(deps)
    with pytest.raises(VoiceGateError) as exc_info:
        await svc.create_preview(
            VoicePreviewRequest(
                video_id="vid_missing_audio",
                audio_provider="elevenlabs_vc_v2",
                range_start_ms=0,
                range_end_ms=60_000,
            )
        )
    assert exc_info.value.status_code == 422
    assert "cached source audio" in str(exc_info.value).lower()
    assert len(storage.assets) == 0
    assert ledger.entries[0]["actual_cost_micros"] == 0
    listed = await jobs.list_voice_jobs("vid_missing_audio")
    assert listed[0].status == "failed"

    # Range & HEAD support on /api/voice/assets/{path}
    standalone = create_standalone_app()
    await standalone.state.voice_deps.storage.save_asset("voice_previews/range_test.mp3", b"0123456789ABCDEF")
    transport = ASGITransport(app=standalone)
    async with AsyncClient(transport=transport, base_url="http://voice-standalone") as client:
        head = await client.head("/api/voice/assets/voice_previews/range_test.mp3")
        assert head.status_code == 200
        assert head.headers["accept-ranges"] == "bytes"
        assert head.headers["content-length"] == "16"

        part = await client.get(
            "/api/voice/assets/voice_previews/range_test.mp3",
            headers={"Range": "bytes=2-5"},
        )
        assert part.status_code == 206
        assert part.headers["content-range"] == "bytes 2-5/16"
        assert part.content == b"2345"

        bad = await client.get(
            "/api/voice/assets/voice_previews/range_test.mp3",
            headers={"Range": "bytes=99-120"},
        )
        assert bad.status_code == 416

        huge = await client.get(
            "/api/voice/assets/voice_previews/range_test.mp3",
            headers={"Range": f"bytes={'9' * 5000}-"},
        )
        assert huge.status_code == 416

