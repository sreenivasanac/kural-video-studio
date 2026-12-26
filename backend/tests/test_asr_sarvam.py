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


def test_sarvam_keyterms_capped_at_50_and_deduplicated() -> None:
    raw_terms = [f"Term_{i}" for i in range(75)] + ["term_0", "  ", "Term_1"]
    normalized = SarvamSaarasV4Adapter.normalize_keyterms(raw_terms)
    assert len(normalized) == MAX_SARVAM_KEYTERMS == 50
    assert normalized[0] == "Term_0"
    assert normalized[-1] == "Term_49"


@pytest.mark.asyncio
async def test_sarvam_rest_route_for_short_audio_with_codemix_and_capped_keyterms() -> None:
    captured_body: dict[str, str] = {}

    def _inspect_rest(request: httpx.Request) -> httpx.Response:
        assert request.headers["api-subscription-key"] == "test-sarvam-key"
        body_text = request.content.decode("utf-8", errors="replace")
        captured_body["raw"] = body_text
        return httpx.Response(
            200,
            json={
                "language_code": "ta-IN",
                "transcript": "Margazhi Thiruppavai Pasuram",
                "timestamps": {
                    "words": ["Margazhi", "Thiruppavai", "Pasuram"],
                    "start_time_seconds": [0.0, 0.7, 1.5],
                    "end_time_seconds": [0.65, 1.45, 2.2],
                },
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
        assert "saaras:v4" in captured_body["raw"]
        assert "codemix" in captured_body["raw"]
        assert "PasuramTerm49" in captured_body["raw"]
        assert "PasuramTerm50" not in captured_body["raw"]
        assert draft.metadata["route"] == "rest"
        assert draft.metadata["keyterms_count"] == 50
        assert draft.timestamp_granularity == "word"
        assert len(draft.segments) == 1
        assert draft.segments[0].words is not None
        assert len(draft.segments[0].words) == 3


@pytest.mark.asyncio
async def test_sarvam_batch_route_for_long_audio_up_to_2hr() -> None:
    captured_json: dict[str, object] = {}

    def _inspect_batch(request: httpx.Request) -> httpx.Response:
        assert request.headers["api-subscription-key"] == "test-sarvam-key"
        captured_json.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "job_id": "sarvam_job_123",
                "language_code": "en-IN",
                "segments": [
                    {
                        "start_time_seconds": 0.0,
                        "end_time_seconds": 4.2,
                        "speaker": "S1",
                        "text": "Advaita Vedanta explains Brahman and Atman.",
                    }
                ],
            },
        )

    with respx.mock(assert_all_called=True) as mock:
        route = mock.post(SarvamSaarasV4Adapter.BATCH_URL).mock(side_effect=_inspect_batch)
        adapter = SarvamSaarasV4Adapter(api_key="test-sarvam-key")
        opts = ASROptions(
            mode="codemix",
            language_code="en-IN",
            keyterms=[f"Vedanta{i}" for i in range(80)],
            diarize=True,
        )
        draft = await adapter.transcribe(MediaRef(video_id="vid_long", duration_sec=3600), opts)

        assert route.called
        params = captured_json["job_parameters"]
        assert isinstance(params, dict)
        assert params["model"] == "saaras:v4"
        assert params["mode"] == "codemix"
        assert params["with_diarization"] is True
        assert len(params["keyterms"]) == 50
        assert draft.metadata["route"] == "batch"
        assert draft.diarized is True
        assert draft.timestamp_granularity == "chunk"
        assert draft.cost_usd_micros > 300_000  # ~60 min diarized (~$0.37/hr)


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
