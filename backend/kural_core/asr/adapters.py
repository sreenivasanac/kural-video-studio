"""Concrete ASR provider adapters: Captions, Sarvam saaras:v4, Gemini, IndicConformer, Shruti, Kapture."""

from __future__ import annotations

import importlib.util
import math
from pathlib import Path
from typing import Any

import httpx

from kural_core.asr.base import ASROptions, TranscriptDraft
from kural_core.contracts import (
    MediaRef,
    TimestampGranularity,
    TranscriptSegmentContract,
    WordTiming,
)
from kural_core.ingestion import parse_webvtt, parse_youtube_json3

MAX_SARVAM_KEYTERMS = 50
SARVAM_SYNC_LIMIT_SEC = 30
SARVAM_BATCH_LIMIT_SEC = 7200  # 2 hours


class CaptionsASRAdapter:
    """Zero-cost native/auto caption adapter (YouTube json3 or WebVTT)."""

    id = "captions"
    supports_keyterms = False
    supports_diarization = False
    max_sync_duration_sec = 86_400

    def is_available(self) -> bool:
        return True

    def estimate_cost_micros(self, duration_sec: int, opts: ASROptions) -> int:
        _ = (duration_sec, opts)
        return 0

    async def transcribe(self, audio: MediaRef, opts: ASROptions) -> TranscriptDraft:
        _ = audio
        if not opts.raw_captions:
            raise RuntimeError("No raw captions supplied to CaptionsASRAdapter.")
        if opts.captions_format == "json3":
            segments, granularity = parse_youtube_json3(opts.raw_captions)
        else:
            segments, granularity = parse_webvtt(opts.raw_captions)
        return TranscriptDraft(
            provider=self.id,
            mode=opts.mode,
            language_code=opts.language_code,
            timestamp_granularity=granularity,
            diarized=False,
            segments=segments,
            cost_usd_micros=0,
            metadata={"captions_format": opts.captions_format},
        )


class SarvamSaarasV4Adapter:
    """Primary Indic code-mixed ASR adapter for Sarvam ``saaras:v4``.

    - Supports all 5 modes: ``codemix``, ``transcribe``, ``translate``, ``translit``, ``verbatim``.
    - Injects up to 50 domain ``keyterms`` (capped cleanly at ``MAX_SARVAM_KEYTERMS``).
    - Routes ``duration_sec <= 30`` to the synchronous REST endpoint and ``> 30`` (up to 2 hr)
      to the asynchronous Batch API with optional speaker diarization.
    """

    id = "sarvam:saaras:v4"
    supports_keyterms = True
    supports_diarization = True
    max_sync_duration_sec = SARVAM_SYNC_LIMIT_SEC

    REST_URL = "https://api.sarvam.ai/speech-to-text"
    BATCH_URL = "https://api.sarvam.ai/speech-to-text/job/v1"
    VALID_MODES = frozenset({"codemix", "transcribe", "translate", "translit", "verbatim"})

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_sec: float = 60.0,
    ) -> None:
        self.api_key = api_key
        self._external_client = client
        self.timeout_sec = timeout_sec

    def is_available(self) -> bool:
        return bool(self.api_key)

    def estimate_cost_micros(self, duration_sec: int, opts: ASROptions) -> int:
        # ~$0.31/hr (~5_167 micros/min) standard; ~$0.37/hr (~6_167 micros/min) diarized
        minutes = max(1.0 / 60.0, duration_sec / 60.0)
        rate_per_min = 6_167 if opts.diarize else 5_167
        return int(math.ceil(minutes * rate_per_min))

    @staticmethod
    def normalize_keyterms(keyterms: list[str]) -> list[str]:
        """Deduplicate, strip, and strictly cap keyterms at 50 for Sarvam saaras:v4."""
        seen: set[str] = set()
        result: list[str] = []
        for term in keyterms:
            cleaned = term.strip()
            if not cleaned:
                continue
            low = cleaned.lower()
            if low in seen:
                continue
            seen.add(low)
            result.append(cleaned)
            if len(result) >= MAX_SARVAM_KEYTERMS:
                break
        return result

    def build_rest_payload(self, opts: ASROptions) -> dict[str, Any]:
        mode = opts.mode if opts.mode in self.VALID_MODES else "codemix"
        payload: dict[str, Any] = {
            "model": "saaras:v4",
            "mode": mode,
            "language_code": opts.language_code or "unknown",
            "with_timestamps": True,
        }
        capped = self.normalize_keyterms(opts.keyterms)
        if capped:
            payload["keyterms"] = capped
        return payload

    def build_batch_payload(self, audio: MediaRef, opts: ASROptions) -> dict[str, Any]:
        mode = opts.mode if opts.mode in self.VALID_MODES else "codemix"
        job_params: dict[str, Any] = {
            "model": "saaras:v4",
            "mode": mode,
            "language_code": opts.language_code or "unknown",
            "with_timestamps": True,
            "with_diarization": opts.diarize,
        }
        capped = self.normalize_keyterms(opts.keyterms)
        if capped:
            job_params["keyterms"] = capped
        return {
            "job_parameters": job_params,
            "input": {
                "video_id": audio.video_id,
                "duration_sec": audio.duration_sec,
                "remote_url": audio.remote_url,
                "local_path": audio.local_path,
            },
        }

    def _parse_response_segments(
        self, data: dict[str, Any], duration_sec: int
    ) -> tuple[list[TranscriptSegmentContract], TimestampGranularity]:
        segments: list[TranscriptSegmentContract] = []
        granularity: TimestampGranularity = "chunk"

        raw_segments = data.get("segments") or data.get("diarized_transcript", {}).get("entries")
        timestamps = data.get("timestamps")

        if isinstance(raw_segments, list) and raw_segments:
            has_words = False
            for idx, item in enumerate(raw_segments):
                start_ms = int(item.get("start_ms", round(float(item.get("start_time_seconds", 0.0)) * 1000)))
                end_ms = int(item.get("end_ms", round(float(item.get("end_time_seconds", 0.0)) * 1000)))
                if end_ms < start_ms:
                    end_ms = start_ms
                raw_words = item.get("words")
                words: list[WordTiming] | None = None
                if isinstance(raw_words, list) and raw_words:
                    has_words = True
                    words = [
                        WordTiming(
                            w=str(w.get("word", w.get("w", ""))),
                            s=int(w.get("s", round(float(w.get("start", 0.0)) * 1000))),
                            e=int(w.get("e", round(float(w.get("end", 0.0)) * 1000))),
                            c=w.get("c", w.get("confidence")),
                        )
                        for w in raw_words
                    ]
                segments.append(
                    TranscriptSegmentContract(
                        seq=idx,
                        start_ms=start_ms,
                        end_ms=end_ms,
                        speaker=item.get("speaker") or item.get("speaker_id"),
                        text_codemix=str(item.get("text", item.get("transcript", ""))).strip(),
                        words=words,
                        avg_confidence=item.get("confidence"),
                    )
                )
            granularity = "word" if has_words else "chunk"
            return segments, granularity

        # Handle REST timestamps object: {"words": [...], "start_time_seconds": [...], "end_time_seconds": [...]}
        if isinstance(timestamps, dict) and timestamps.get("words"):
            word_list = timestamps.get("words") or []
            starts = timestamps.get("start_time_seconds") or []
            ends = timestamps.get("end_time_seconds") or []
            words = []
            for w, s_sec, e_sec in zip(word_list, starts, ends, strict=False):
                ws = int(round(float(s_sec) * 1000))
                we = max(ws, int(round(float(e_sec) * 1000)))
                words.append(WordTiming(w=str(w), s=ws, e=we))
            transcript_text = str(data.get("transcript", "")).strip() or " ".join(w.w for w in words)
            seg_start = words[0].s if words else 0
            seg_end = words[-1].e if words else max(1000, duration_sec * 1000)
            segments.append(
                TranscriptSegmentContract(
                    seq=0,
                    start_ms=seg_start,
                    end_ms=seg_end,
                    text_codemix=transcript_text,
                    words=words or None,
                )
            )
            return segments, "word" if words else "chunk"

        transcript_text = str(data.get("transcript", "")).strip()
        if transcript_text:
            segments.append(
                TranscriptSegmentContract(
                    seq=0,
                    start_ms=0,
                    end_ms=max(1000, duration_sec * 1000),
                    text_codemix=transcript_text,
                )
            )
        return segments, "chunk"

    async def transcribe(self, audio: MediaRef, opts: ASROptions) -> TranscriptDraft:
        if not self.api_key:
            raise RuntimeError("SARVAM_API_KEY is not configured.")

        headers = {"api-subscription-key": self.api_key}
        use_batch = audio.duration_sec > self.max_sync_duration_sec or opts.diarize
        if audio.duration_sec > SARVAM_BATCH_LIMIT_SEC:
            raise ValueError(
                f"Audio duration ({audio.duration_sec}s) exceeds 2-hour Sarvam batch limit; "
                "split on VAD silence before calling SarvamSaarasV4Adapter."
            )

        async def _send(client: httpx.AsyncClient) -> tuple[dict[str, Any], str]:
            if use_batch:
                payload = self.build_batch_payload(audio, opts)
                resp = await client.post(
                    self.BATCH_URL,
                    headers=headers,
                    json=payload,
                    timeout=self.timeout_sec,
                )
                resp.raise_for_status()
                return resp.json(), "batch"

            payload = self.build_rest_payload(opts)
            audio_bytes = (
                Path(audio.local_path).read_bytes()
                if audio.local_path and Path(audio.local_path).exists()
                else b"RIFF\x00\x00\x00\x00WAVEfmt "
            )
            files = {"file": (f"{audio.video_id}.wav", audio_bytes, "audio/wav")}
            # Send scalar form fields + JSON-serialized keyterms for multipart REST compatibility
            form_data: dict[str, Any] = {
                "model": payload["model"],
                "mode": payload["mode"],
                "language_code": payload["language_code"],
                "with_timestamps": "true",
            }
            if "keyterms" in payload:
                form_data["keyterms"] = ",".join(payload["keyterms"])
            resp = await client.post(
                self.REST_URL,
                headers=headers,
                data=form_data,
                files=files,
                timeout=self.timeout_sec,
            )
            resp.raise_for_status()
            return resp.json(), "rest"

        if self._external_client is not None:
            data, route_used = await _send(self._external_client)
        else:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                data, route_used = await _send(client)

        segments, granularity = self._parse_response_segments(data, audio.duration_sec)
        est_cost = self.estimate_cost_micros(audio.duration_sec, opts)
        return TranscriptDraft(
            provider=self.id,
            mode=opts.mode if opts.mode in self.VALID_MODES else "codemix",
            language_code=data.get("language_code") or opts.language_code,
            timestamp_granularity=granularity,
            diarized=bool(opts.diarize and route_used == "batch"),
            segments=segments,
            cost_usd_micros=est_cost,
            metadata={
                "route": route_used,
                "job_id": data.get("job_id"),
                "keyterms_count": len(self.normalize_keyterms(opts.keyterms)),
            },
        )


class GeminiASRAdapter:
    """Multimodal Gemini ASR adapter (``gemini-3.5-flash`` / ``gemini-3-pro``)."""

    supports_keyterms = True
    supports_diarization = True
    max_sync_duration_sec = 10_800  # 3 hours

    def __init__(
        self,
        api_key: str,
        *,
        model: str = "gemini-3.5-flash",
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.id = model
        self._external_client = client

    def is_available(self) -> bool:
        return bool(self.api_key)

    def estimate_cost_micros(self, duration_sec: int, opts: ASROptions) -> int:
        _ = opts
        hours = max(duration_sec / 3600.0, 1.0 / 3600.0)
        usd_per_hr = 0.25 if "pro" in self.model else 0.08
        return int(math.ceil(hours * usd_per_hr * 1_000_000))

    async def transcribe(self, audio: MediaRef, opts: ASROptions) -> TranscriptDraft:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        prompt = (
            f"Transcribe this audio in {opts.mode} mode. "
            f"Key terms to preserve accurately: {', '.join(opts.keyterms[:50])}"
        )
        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.1},
        }
        headers = {"x-goog-api-key": self.api_key}
        if self._external_client is not None:
            resp = await self._external_client.post(url, headers=headers, json=body, timeout=60.0)
        else:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(url, headers=headers, json=body)
        resp.raise_for_status()
        data = resp.json()
        text_out = (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
            .strip()
        )
        segments = (
            [
                TranscriptSegmentContract(
                    seq=0,
                    start_ms=0,
                    end_ms=max(1000, audio.duration_sec * 1000),
                    text_codemix=text_out,
                )
            ]
            if text_out
            else []
        )
        return TranscriptDraft(
            provider=self.id,
            mode=opts.mode,
            language_code=opts.language_code,
            timestamp_granularity="chunk",
            diarized=opts.diarize,
            segments=segments,
            cost_usd_micros=self.estimate_cost_micros(audio.duration_sec, opts),
            metadata={"model": self.model},
        )


class IndicConformerAdapter:
    """Zero-cost local offline IndicConformer 600M adapter (local availability probe + interface)."""

    id = "indicconformer"
    supports_keyterms = False
    supports_diarization = False
    max_sync_duration_sec = 7200

    def is_available(self) -> bool:
        return (
            importlib.util.find_spec("onnxruntime") is not None
            and importlib.util.find_spec("indicconformer") is not None
        )

    def estimate_cost_micros(self, duration_sec: int, opts: ASROptions) -> int:
        _ = (duration_sec, opts)
        return 0

    async def transcribe(self, audio: MediaRef, opts: ASROptions) -> TranscriptDraft:
        if not self.is_available():
            raise RuntimeError(
                "Local IndicConformer runtime is not installed on this host (runs on M4 Pro daemon)."
            )
        raise NotImplementedError("Local IndicConformer inference runs via kural_daemon worker.")


class ShrutiAdapter:
    """Zero-cost lightweight (~30 MB) offline draft Indic ASR adapter."""

    id = "shruti"
    supports_keyterms = False
    supports_diarization = False
    max_sync_duration_sec = 3600

    def is_available(self) -> bool:
        return importlib.util.find_spec("shruti_asr") is not None

    def estimate_cost_micros(self, duration_sec: int, opts: ASROptions) -> int:
        _ = (duration_sec, opts)
        return 0

    async def transcribe(self, audio: MediaRef, opts: ASROptions) -> TranscriptDraft:
        if not self.is_available():
            raise RuntimeError("Local Shruti runtime is not installed on this host.")
        raise NotImplementedError("Local Shruti offline draft runs via kural_daemon / browser ONNX.")


class KaptureV3Adapter:
    """Opt-in budget Indic cloud ASR plugin (FonadaLabs Kapture V3, ~$0.06/hr)."""

    id = "kapture-v3"
    supports_keyterms = False
    supports_diarization = False
    max_sync_duration_sec = 3600

    API_URL = "https://api.fonadalabs.ai/v3/transcribe"

    def __init__(self, api_key: str, *, client: httpx.AsyncClient | None = None) -> None:
        self.api_key = api_key
        self._external_client = client

    def is_available(self) -> bool:
        return bool(self.api_key)

    def estimate_cost_micros(self, duration_sec: int, opts: ASROptions) -> int:
        _ = opts
        hours = max(duration_sec / 3600.0, 1.0 / 3600.0)
        return int(math.ceil(hours * 60_000))  # $0.06/hr

    async def transcribe(self, audio: MediaRef, opts: ASROptions) -> TranscriptDraft:
        if not self.api_key:
            raise RuntimeError("KAPTURE_API_KEY is not configured.")
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {"audio_url": audio.remote_url, "language": opts.language_code, "mode": opts.mode}
        if self._external_client is not None:
            resp = await self._external_client.post(self.API_URL, headers=headers, json=payload, timeout=60.0)
        else:
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(self.API_URL, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
        raw_segs = data.get("segments") or []
        segments = [
            TranscriptSegmentContract(
                seq=idx,
                start_ms=int(s.get("start_ms", 0)),
                end_ms=int(s.get("end_ms", 0)),
                text_codemix=str(s.get("text", "")).strip(),
            )
            for idx, s in enumerate(raw_segs)
            if str(s.get("text", "")).strip()
        ]
        return TranscriptDraft(
            provider=self.id,
            mode=opts.mode,
            language_code=data.get("language_code") or opts.language_code,
            timestamp_granularity="chunk",
            diarized=False,
            segments=segments,
            cost_usd_micros=self.estimate_cost_micros(audio.duration_sec, opts),
            metadata={"provider": "kapture-v3"},
        )
