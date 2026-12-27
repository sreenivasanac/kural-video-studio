"""Mocked tests for Gemini inline/Files API audio ASR and optional Kikiwake router."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import httpx
import pytest
import respx

from kural_api.deps import build_asr_router
from kural_core.asr import ASROptions, GeminiASRAdapter
from kural_core.asr.language_router import KikiwakeLanguageRouter
from kural_core.config import AppSettings
from kural_core.contracts import MediaRef


@pytest.mark.asyncio
async def test_gemini_asr_requires_local_audio_file() -> None:
    adapter = GeminiASRAdapter("fake-gemini-key", model="gemini-3.5-flash")
    assert adapter.is_available() is True

    missing_ref = MediaRef(video_id="v1", local_path=None, remote_url="https://youtube.com/watch?v=abc")
    with pytest.raises(RuntimeError, match="local_path"):
        await adapter.transcribe(missing_ref, ASROptions())


@pytest.mark.asyncio
@respx.mock
async def test_gemini_asr_inline_audio_parses_segments_json(tmp_path: Path) -> None:
    audio_file = tmp_path / "sample.wav"
    audio_file.write_bytes(b"RIFF1234WAVEfmt ")

    route = respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": '[{"start_ms": 0, "end_ms": 2400, "speaker": "Swami", "text": "Brahman is consciousness."}]'
                                }
                            ]
                        }
                    }
                ]
            },
        )
    )

    async with httpx.AsyncClient() as client:
        adapter = GeminiASRAdapter("fake-gemini-key", client=client)
        draft = await adapter.transcribe(
            MediaRef(video_id="v2", local_path=str(audio_file), duration_sec=30),
            ASROptions(mode="codemix", keyterms=["Brahman", "Advaita"]),
        )

    assert route.called
    req_json = route.calls[0].request.content.decode("utf-8")
    assert '"inline_data"' in req_json
    assert draft.provider == "gemini-3.5-flash"
    assert draft.timestamp_granularity == "chunk"
    assert draft.metadata["upload_mode"] == "inline"
    assert len(draft.segments) == 1
    assert draft.segments[0].speaker == "Swami"
    assert "Brahman" in draft.segments[0].text_codemix


@pytest.mark.asyncio
@respx.mock
async def test_gemini_asr_resumable_files_api_and_delete_cleanup_on_error(tmp_path: Path) -> None:
    audio_file = tmp_path / "long_talk.m4a"
    audio_file.write_bytes(b"A" * 64)

    start_route = respx.post(
        "https://generativelanguage.googleapis.com/upload/v1beta/files"
    ).mock(
        return_value=httpx.Response(
            200,
            headers={"x-goog-upload-url": "https://generativelanguage.googleapis.com/upload/session/xyz"},
            json={},
        )
    )
    upload_route = respx.post(
        "https://generativelanguage.googleapis.com/upload/session/xyz"
    ).mock(
        return_value=httpx.Response(
            200,
            json={"file": {"name": "files/abc123", "uri": "https://files.example/abc123"}},
        )
    )
    gen_route = respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3-pro:generateContent"
    ).mock(return_value=httpx.Response(500, json={"error": "boom"}))
    del_route = respx.delete(
        "https://generativelanguage.googleapis.com/v1beta/files/abc123"
    ).mock(return_value=httpx.Response(200, json={}))

    async with httpx.AsyncClient() as client:
        adapter = GeminiASRAdapter("fake-gemini-key", model="gemini-3-pro", client=client)
        adapter.INLINE_MAX_BYTES = 10
        with pytest.raises(httpx.HTTPStatusError):
            await adapter.transcribe(
                MediaRef(video_id="v3", local_path=str(audio_file), duration_sec=600),
                ASROptions(mode="codemix"),
            )

    assert start_route.called
    assert upload_route.called
    assert gen_route.called
    assert '"file_data"' in gen_route.calls[0].request.content.decode("utf-8")
    assert del_route.called


def test_kikiwake_graceful_fallback_and_stub_detection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio_file = tmp_path / "clip.wav"
    audio_file.write_bytes(b"RIFF")

    absent = KikiwakeLanguageRouter(module_name="nonexistent_kikiwake_pkg")
    assert absent.is_available() is False
    res_absent = absent.detect(audio_file)
    assert res_absent.language_code == "unknown"
    assert res_absent.available is False

    fake_mod = types.ModuleType("fake_kikiwake_mod")
    fake_mod.detect_language = lambda path, sample_sec=1.5: ("ta-IN", 0.94)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "fake_kikiwake_mod", fake_mod)
    stub = KikiwakeLanguageRouter(module_name="fake_kikiwake_mod")
    assert stub.is_available() is True
    res_ok = stub.detect(audio_file)
    assert res_ok.language_code == "ta-IN"
    assert res_ok.confidence == 0.94


def test_build_asr_router_registers_gemini_models() -> None:
    cfg = AppSettings(gemini_api_key="test-gem-key")
    router = build_asr_router(cfg)
    g_flash = router.get("gemini-3.5-flash")
    g_pro = router.get("gemini-3-pro")
    assert g_flash is not None and g_flash.is_available() is True
    assert g_pro is not None and g_pro.is_available() is True


@pytest.mark.asyncio
@respx.mock
async def test_gemini_polls_processing_file_and_rejects_truncated_json(tmp_path: Path) -> None:
    audio_file = tmp_path / "proc_talk.m4a"
    audio_file.write_bytes(b"B" * 64)

    respx.post("https://generativelanguage.googleapis.com/upload/v1beta/files").mock(
        return_value=httpx.Response(
            200,
            headers={"x-goog-upload-url": "https://generativelanguage.googleapis.com/upload/session/p1"},
            json={},
        )
    )
    respx.post("https://generativelanguage.googleapis.com/upload/session/p1").mock(
        return_value=httpx.Response(
            200,
            json={
                "file": {
                    "name": "files/proc123",
                    "uri": "https://files.example/proc123",
                    "state": "PROCESSING",
                }
            },
        )
    )
    poll_route = respx.get("https://generativelanguage.googleapis.com/v1beta/files/proc123").mock(
        return_value=httpx.Response(
            200,
            json={
                "name": "files/proc123",
                "uri": "https://files.example/proc123",
                "state": "ACTIVE",
            },
        )
    )
    respx.post(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:generateContent"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "finishReason": "MAX_TOKENS",
                        "content": {"parts": [{"text": '[{"start_ms":0,"text":"cut'}]},
                    }
                ]
            },
        )
    )
    del_route = respx.delete("https://generativelanguage.googleapis.com/v1beta/files/proc123").mock(
        return_value=httpx.Response(200, json={})
    )

    async with httpx.AsyncClient() as client:
        adapter = GeminiASRAdapter(
            "fake-gemini-key",
            client=client,
            poll_interval_sec=0.0,
        )
        adapter.INLINE_MAX_BYTES = 10
        with pytest.raises(RuntimeError, match="MAX_TOKENS"):
            await adapter.transcribe(
                MediaRef(video_id="v_proc", local_path=str(audio_file), duration_sec=60),
                ASROptions(),
            )
    assert poll_route.called
    assert del_route.called

    with pytest.raises(RuntimeError, match="malformed JSON"):
        GeminiASRAdapter._parse_segment_json('[{"start_ms":0,"text":"unterminated', 60)
    with pytest.raises(RuntimeError, match="empty"):
        GeminiASRAdapter._parse_segment_json("", 60, expect_json=True)
    with pytest.raises(RuntimeError, match="unexpected JSON"):
        GeminiASRAdapter._parse_segment_json('"Unable to transcribe"', 60, expect_json=True)
    with pytest.raises(RuntimeError, match="malformed JSON"):
        GeminiASRAdapter._parse_segment_json("Plain text refusal", 60, expect_json=True)
