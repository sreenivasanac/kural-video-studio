"""Tests for Sarvam saaras:v4 adapter (REST vs Batch, 50-keyterm cap, codemix) & lazy transforms."""

from __future__ import annotations

import json

import httpx
import pytest
import respx
from sqlalchemy.ext.asyncio import AsyncSession

from kural_core.asr import (
    MAX_SARVAM_KEYTERMS,
    ASROptions,
    ASRRouter,
    CaptionsASRAdapter,
    SarvamSaarasV4Adapter,
    transform_chapter_script,
)
from kural_core.contracts import MediaRef
from kural_core.models import Transcript, TranscriptSegment, Video


def test_sarvam_keyterms_capped_at_50_chars_64_and_deduplicated() -> None:
    long_term = "A" * 80
    raw_terms = [long_term] + [f"Term_{i}" for i in range(75)] + ["term_0", "  ", "Term_1"]
    normalized = SarvamSaarasV4Adapter.normalize_keyterms(raw_terms)
    assert len(normalized) == MAX_SARVAM_KEYTERMS == 50
    assert len(normalized[0]) == 64
    assert normalized[1] == "Term_0"
    assert normalized[-1] == "Term_48"


@pytest.mark.asyncio
async def test_sarvam_rest_route_for_short_audio_with_json_keyterms_and_null_words() -> None:
    captured_body: dict[str, str] = {}

    def _inspect_rest(request: httpx.Request) -> httpx.Response:
        assert request.headers["api-subscription-key"] == "test-sarvam-key"
        body_text = request.content.decode("utf-8", errors="replace")
        captured_body["raw"] = body_text
        return httpx.Response(
            200,
            json={
                "language_code": "ta-IN",
                "transcript": "Margazhi Thiruppavai Pasuram. Andal sang it.",
                "words": [
                    {"text": "Margazhi", "start": 0.02, "end": 0.65},
                    {"text": "Thiruppavai", "start": None, "end": None},
                    {"text": "Pasuram.", "start": 1.10, "end": 1.75},
                    {"text": "Andal", "start": 2.90, "end": 3.30},
                    {"text": "sang", "start": 3.32, "end": 3.55},
                    {"text": "it.", "start": 3.60, "end": 3.80},
                ],
            },
        )

    with respx.mock(assert_all_called=True) as mock:
        route = mock.post(SarvamSaarasV4Adapter.REST_URL).mock(side_effect=_inspect_rest)
        adapter = SarvamSaarasV4Adapter(api_key="test-sarvam-key")
        opts = ASROptions(
            mode="codemix",
            language_code="ta-IN",
            keyterms=[f"PasuramTerm{i}" for i in range(65)],
            diarize=False,
        )
        draft = await adapter.transcribe(MediaRef(video_id="vid_short", duration_sec=25), opts)

        assert route.called
        assert 'name="model"' in captured_body["raw"]
        assert 'name="timestamp_granularity"' in captured_body["raw"]
        assert "word" in captured_body["raw"]
        assert "with_timestamps" not in captured_body["raw"]
        # Keyterms MUST be serialized as a JSON array string
        expected_json = json.dumps([f"PasuramTerm{i}" for i in range(50)])
        assert expected_json in captured_body["raw"]
        assert "PasuramTerm50" not in captured_body["raw"]
        assert draft.metadata["route"] == "rest"
        assert draft.metadata["keyterms_count"] == 50
        assert draft.metadata["total_words"] == 6
        assert draft.metadata["timed_words"] == 5
        assert draft.metadata["null_words"] == 1
        assert draft.timestamp_granularity == "word"
        assert len(draft.segments) == 2
        assert draft.segments[0].text_codemix == "Margazhi Thiruppavai Pasuram."
        assert draft.segments[0].words is not None
        assert len(draft.segments[0].words) == 2
        assert draft.segments[1].text_codemix == "Andal sang it."


@pytest.mark.asyncio
async def test_sarvam_translate_mode_uses_segment_granularity() -> None:
    captured_body: dict[str, str] = {}

    def _inspect_rest(request: httpx.Request) -> httpx.Response:
        captured_body["raw"] = request.content.decode("utf-8", errors="replace")
        return httpx.Response(
            200,
            json={
                "language_code": "en-IN",
                "segments": [{"start": 0.0, "end": 4.0, "text": "Translated line."}],
            },
        )

    with respx.mock(assert_all_called=True) as mock:
        mock.post(SarvamSaarasV4Adapter.REST_URL).mock(side_effect=_inspect_rest)
        adapter = SarvamSaarasV4Adapter(api_key="test-sarvam-key")
        draft = await adapter.transcribe(
            MediaRef(video_id="vid_tr", duration_sec=10),
            ASROptions(mode="translate", language_code="ta-IN"),
        )
        assert "segment" in captured_body["raw"]
        assert draft.metadata["requested_granularity"] == "segment"
        assert draft.timestamp_granularity == "chunk"
        assert draft.segments[0].text_codemix == "Translated line."


@pytest.mark.asyncio
async def test_sarvam_batch_five_step_workflow_for_long_audio() -> None:
    captured_init: dict[str, object] = {}
    put_headers_seen: dict[str, str] = {}
    dl_headers_seen: dict[str, str] = {}
    status_calls = 0

    def _init_job(request: httpx.Request) -> httpx.Response:
        assert request.headers["api-subscription-key"] == "test-sarvam-key"
        captured_init.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"job_id": "sarvam_job_123"})

    def _upload_files(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        assert body["job_id"] == "sarvam_job_123"
        fname = body["files"][0]
        return httpx.Response(
            200,
            json={
                "storage_container_type": "Azure",
                "upload_urls": {
                    fname: {
                        "file_url": "https://fakeblob.blob.core.windows.net/sarvam/in.wav?sig=up"
                    }
                },
            },
        )

    def _put_blob(request: httpx.Request) -> httpx.Response:
        put_headers_seen.update(dict(request.headers))
        assert "api-subscription-key" not in request.headers
        assert request.headers["x-ms-blob-type"] == "BlockBlob"
        return httpx.Response(201)

    def _start_job(request: httpx.Request) -> httpx.Response:
        assert request.headers["api-subscription-key"] == "test-sarvam-key"
        return httpx.Response(200, json={"job_state": "Pending"})

    def _status_job(request: httpx.Request) -> httpx.Response:
        nonlocal status_calls
        status_calls += 1
        assert request.headers["api-subscription-key"] == "test-sarvam-key"
        if status_calls == 1:
            return httpx.Response(200, json={"job_state": "Pending", "job_details": []})
        return httpx.Response(
            200,
            json={
                "job_state": "Completed",
                "job_details": [{"outputs": [{"file_name": "vid_long.json"}]}],
            },
        )

    def _download_files(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        assert body == {"job_id": "sarvam_job_123", "files": ["vid_long.json"]}
        return httpx.Response(
            200,
            json={
                "download_urls": {
                    "vid_long.json": {
                        "file_url": "https://fakeblob.blob.core.windows.net/sarvam/vid_long.json?sig=dl"
                    }
                }
            },
        )

    def _fetch_json(request: httpx.Request) -> httpx.Response:
        dl_headers_seen.update(dict(request.headers))
        assert "api-subscription-key" not in request.headers
        return httpx.Response(
            200,
            json={
                "language_code": "en-IN",
                "diarized_transcript": {
                    "entries": [
                        {
                            "start_time_seconds": 0.0,
                            "end_time_seconds": 4.2,
                            "speaker_id": "SPEAKER_00",
                            "transcript": "Advaita Vedanta explains Brahman and Atman.",
                        }
                    ]
                },
            },
        )

    with respx.mock(assert_all_called=True) as mock:
        mock.post(SarvamSaarasV4Adapter.BATCH_URL).mock(side_effect=_init_job)
        mock.post(f"{SarvamSaarasV4Adapter.BATCH_URL}/upload-files").mock(side_effect=_upload_files)
        mock.put("https://fakeblob.blob.core.windows.net/sarvam/in.wav?sig=up").mock(
            side_effect=_put_blob
        )
        mock.post(f"{SarvamSaarasV4Adapter.BATCH_URL}/sarvam_job_123/start").mock(
            side_effect=_start_job
        )
        mock.get(f"{SarvamSaarasV4Adapter.BATCH_URL}/sarvam_job_123/status").mock(
            side_effect=_status_job
        )
        mock.post(f"{SarvamSaarasV4Adapter.BATCH_URL}/download-files").mock(
            side_effect=_download_files
        )
        mock.get("https://fakeblob.blob.core.windows.net/sarvam/vid_long.json?sig=dl").mock(
            side_effect=_fetch_json
        )

        adapter = SarvamSaarasV4Adapter(
            api_key="test-sarvam-key",
            poll_interval_sec=0.0,
            max_wait_sec=10.0,
        )
        opts = ASROptions(
            mode="codemix",
            language_code="en-IN",
            keyterms=[f"Vedanta{i}" for i in range(80)],
            diarize=True,
        )
        draft = await adapter.transcribe(MediaRef(video_id="vid_long", duration_sec=3600), opts)

        params = captured_init["job_parameters"]
        assert isinstance(params, dict)
        assert params["model"] == "saaras:v4"
        assert params["mode"] == "codemix"
        assert params["timestamp_granularity"] == "word"
        assert params["with_diarization"] is True
        assert len(params["keyterms"]) == 50
        assert put_headers_seen["x-ms-blob-type"] == "BlockBlob"
        assert "api-subscription-key" not in dl_headers_seen
        assert status_calls == 2
        assert draft.metadata["route"] == "batch"
        assert draft.metadata["job_id"] == "sarvam_job_123"
        assert draft.diarized is True
        assert draft.timestamp_granularity == "chunk"
        assert draft.segments[0].speaker == "SPEAKER_00"
        assert draft.cost_usd_micros > 300_000


@pytest.mark.asyncio
async def test_asr_router_fallback_and_lazy_chapter_transform(db_session: AsyncSession) -> None:
    router = ASRRouter()
    router.register(SarvamSaarasV4Adapter(api_key=""))  # unavailable -> skipped
    router.register(CaptionsASRAdapter())

    raw_vtt = "WEBVTT\n\n00:00:00.000 --> 00:00:03.000\nAdvaita Vedanta inquiry.\n"
    draft = await router.transcribe(
        MediaRef(video_id="vid_fb", duration_sec=3),
        ASROptions(mode="codemix", raw_captions=raw_vtt, captions_format="vtt"),
        provider_chain=["sarvam:saaras:v4", "captions"],
    )
    assert draft.provider == "captions"
    assert len(draft.segments) == 1

    # Persist and test lazy per-chapter script transform caching
    video = Video(
        source_platform="youtube",
        source_id="lazyTest001",
        source_url="https://www.youtube.com/watch?v=lazyTest001",
        title="Lazy Transform Test",
        status="ready",
    )
    db_session.add(video)
    await db_session.flush()
    trn = Transcript(
        video_id=video.id,
        provider="captions",
        mode="codemix",
        timestamp_granularity="chunk",
        is_active=True,
    )
    db_session.add(trn)
    await db_session.flush()
    db_session.add(
        TranscriptSegment(
            transcript_id=trn.id,
            seq=0,
            start_ms=0,
            end_ms=3000,
            text_codemix="Advaita Vedanta inquiry.",
        )
    )
    await db_session.commit()

    calls = 0

    async def _fake_transformer(texts, target_script, _keyterms):
        nonlocal calls
        calls += 1
        return [f"[{target_script}] {t}" for t in texts]

    first = await transform_chapter_script(
        db_session,
        transcript_id=trn.id,
        target_script="native",
        transformer=_fake_transformer,
    )
    assert calls == 1
    assert first[0].text_native == "[native] Advaita Vedanta inquiry."

    # Second call for the same range must hit DB cache with zero transformer calls
    second = await transform_chapter_script(
        db_session,
        transcript_id=trn.id,
        target_script="native",
        transformer=_fake_transformer,
    )
    assert calls == 1
    assert second[0].text_native == "[native] Advaita Vedanta inquiry."


@pytest.mark.asyncio
async def test_api_run_video_asr_persists_transcript_and_cost_ledger(
    authed_client: httpx.AsyncClient,
    test_settings: object,
    tmp_path: object,
) -> None:
    from pathlib import Path

    from kural_core.config import AppSettings
    from kural_core.db import create_engine_and_sessionmaker
    from kural_core.models import Video as VideoModel

    assert isinstance(test_settings, AppSettings)
    assert isinstance(tmp_path, Path)

    wav_path = test_settings.media_path / "audio" / "asr_api_test.wav"
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    wav_path.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00" + b"\x00" * 64)

    ing = await authed_client.post(
        "/api/videos/ingest",
        json={
            "url": "https://www.youtube.com/watch?v=AsrApiTest1",
            "title": "Sarvam API Test Discourse",
            "duration_sec": 12,
        },
    )
    assert ing.status_code == 202, ing.text
    vid_id = ing.json()["video_id"]
    assert ing.json()["status"] == "pending"

    # Attach local cached audio file so run_video_asr avoids invoking yt-dlp
    engine, sf = create_engine_and_sessionmaker(test_settings.kural_db_url)
    try:
        async with sf() as s:
            v = await s.get(VideoModel, vid_id)
            assert v is not None
            v.media_cache_json = {"local_path": str(wav_path)}
            await s.commit()
    finally:
        await engine.dispose()

    # Register a keyed Sarvam adapter directly on the ASGI app's ASR router
    asgi_app = authed_client._transport.app  # type: ignore[attr-defined]
    asr_router: ASRRouter = asgi_app.state.asr_router
    asr_router.register(SarvamSaarasV4Adapter(api_key="test-sarvam-key"))

    with respx.mock(assert_all_called=True) as mock:
        mock.post(SarvamSaarasV4Adapter.REST_URL).mock(
            return_value=httpx.Response(
                200,
                json={
                    "language_code": "ta-IN",
                    "transcript": "Thiruppavai Margazhi.",
                    "words": [
                        {"text": "Thiruppavai", "start": 0.0, "end": 0.7},
                        {"text": "Margazhi.", "start": 0.8, "end": 1.4},
                    ],
                },
            )
        )
        resp = await authed_client.post(
            f"/api/videos/{vid_id}/asr",
            json={"provider_chain": ["sarvam:saaras:v4"], "mode": "codemix"},
        )

    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["transcript"]["provider"] == "sarvam:saaras:v4"
    assert data["transcript"]["timestamp_granularity"] == "word"
    assert len(data["transcript"]["segments"]) == 1
    assert data["cost_ledger_id"] is not None

    detail = await authed_client.get(f"/api/videos/{vid_id}")
    assert detail.status_code == 200
    assert detail.json()["status"] == "ready"

    ledger = await authed_client.get("/api/cost/ledger")
    assert ledger.status_code == 200
    assert any(entry["id"] == data["cost_ledger_id"] and entry["category"] == "asr" for entry in ledger.json())


@pytest.mark.asyncio
async def test_captions_fallback_still_enforces_budget_and_gemini_enabled(
    authed_client: httpx.AsyncClient,
    test_settings: object,
) -> None:
    from kural_core.asr import GeminiASRAdapter
    from kural_core.config import AppSettings
    from kural_core.db import create_engine_and_sessionmaker
    from kural_core.models import Video as VideoModel

    # M3 enables Gemini audio ASR via inline base64 / resumable Files API when API key is set
    assert GeminiASRAdapter(api_key="fake-gemini-key").is_available() is True
    assert GeminiASRAdapter(api_key="").is_available() is False

    assert isinstance(test_settings, AppSettings)
    wav_path = test_settings.media_path / "audio" / "budget_fb.wav"
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    wav_path.write_bytes(b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00" + b"\x00" * 64)

    ing = await authed_client.post(
        "/api/videos/ingest",
        json={
            "url": "https://www.youtube.com/watch?v=BudgetFb001",
            "title": "Budget Guard Fallback Test",
            "duration_sec": 20,
        },
    )
    assert ing.status_code == 202
    vid_id = ing.json()["video_id"]

    engine, sf = create_engine_and_sessionmaker(test_settings.kural_db_url)
    try:
        async with sf() as s:
            v = await s.get(VideoModel, vid_id)
            assert v is not None
            v.media_cache_json = {"local_path": str(wav_path)}
            await s.commit()
    finally:
        await engine.dispose()

    asgi_app = authed_client._transport.app  # type: ignore[attr-defined]
    asgi_app.state.asr_router.register(SarvamSaarasV4Adapter(api_key="test-sarvam-key"))

    # Tight cap of $0.0001 must reject fallback to Sarvam with HTTP 402 even when chain starts with captions
    await authed_client.patch(
        "/api/settings",
        json={"settings": {"compute_budget": {"max_auto_spend_usd": 0.0001}}},
    )
    blocked = await authed_client.post(
        f"/api/videos/{vid_id}/asr",
        json={"provider_chain": ["captions", "sarvam:saaras:v4"], "mode": "codemix"},
    )
    assert blocked.status_code == 402, blocked.text
