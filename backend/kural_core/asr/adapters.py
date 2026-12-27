"""Concrete ASR provider adapters: Captions, Sarvam saaras:v4, Gemini, IndicConformer, Shruti, Kapture."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import importlib.util
import json
import math
import time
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
MAX_SARVAM_KEYTERM_CHARS = 64
SARVAM_SYNC_LIMIT_SEC = 30
SARVAM_BATCH_LIMIT_SEC = 7200  # 2 hours
_SENTENCE_END_CHARS = (".", "?", "!", "।")


def _infer_audio_mime(name_or_path: str) -> str:
    suffix = Path(name_or_path).suffix.lower()
    return {
        ".wav": "audio/wav",
        ".m4a": "audio/mp4",
        ".mp4": "audio/mp4",
        ".mp3": "audio/mpeg",
        ".mpeg": "audio/mpeg",
        ".webm": "audio/webm",
        ".ogg": "audio/ogg",
        ".opus": "audio/ogg",
        ".flac": "audio/flac",
        ".aac": "audio/aac",
    }.get(suffix, "audio/wav")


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
        poll_interval_sec: float = 2.0,
        max_wait_sec: float = 300.0,
    ) -> None:
        self.api_key = api_key
        self._external_client = client
        self.timeout_sec = timeout_sec
        self.poll_interval_sec = poll_interval_sec
        self.max_wait_sec = max_wait_sec

    def is_available(self) -> bool:
        return bool(self.api_key)

    def estimate_cost_micros(self, duration_sec: int, opts: ASROptions) -> int:
        # ~$0.31/hr (~5_167 micros/min) standard; ~$0.37/hr (~6_167 micros/min) diarized
        minutes = max(1.0 / 60.0, duration_sec / 60.0)
        rate_per_min = 6_167 if opts.diarize else 5_167
        return int(math.ceil(minutes * rate_per_min))

    @staticmethod
    def normalize_keyterms(keyterms: list[str]) -> list[str]:
        """Deduplicate, strip, cap each term at 64 chars, and cap total count at 50."""
        seen: set[str] = set()
        result: list[str] = []
        for term in keyterms:
            cleaned = term.strip()[:MAX_SARVAM_KEYTERM_CHARS].strip()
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

    @classmethod
    def _resolve_mode_and_granularity(cls, opts: ASROptions) -> tuple[str, str]:
        mode = opts.mode if opts.mode in cls.VALID_MODES else "codemix"
        # Sarvam saaras:v4 returns HTTP 400 if timestamp_granularity="word" with mode="translate"
        granularity = "segment" if mode == "translate" else "word"
        return mode, granularity

    def build_rest_payload(self, opts: ASROptions) -> dict[str, Any]:
        mode, granularity = self._resolve_mode_and_granularity(opts)
        payload: dict[str, Any] = {
            "model": "saaras:v4",
            "mode": mode,
            "language_code": opts.language_code or "unknown",
            "timestamp_granularity": granularity,
        }
        capped = self.normalize_keyterms(opts.keyterms)
        if capped:
            payload["keyterms"] = capped
        return payload

    def build_batch_payload(self, audio: MediaRef, opts: ASROptions) -> dict[str, Any]:
        _ = audio
        mode, granularity = self._resolve_mode_and_granularity(opts)
        job_params: dict[str, Any] = {
            "model": "saaras:v4",
            "mode": mode,
            "language_code": opts.language_code or "unknown",
            "timestamp_granularity": granularity,
            "with_diarization": opts.diarize,
        }
        capped = self.normalize_keyterms(opts.keyterms)
        if capped:
            job_params["keyterms"] = capped
        return {"job_parameters": job_params}

    @staticmethod
    def _read_audio_file(audio: MediaRef) -> tuple[str, bytes, str]:
        if audio.local_path and Path(audio.local_path).exists():
            path = Path(audio.local_path)
            filename = path.name
            mime_type = _infer_audio_mime(filename)
            return filename, path.read_bytes(), mime_type
        filename = f"{audio.video_id}.wav"
        return filename, b"RIFF\x00\x00\x00\x00WAVEfmt ", "audio/wav"

    @staticmethod
    def _group_word_entries(
        raw_words: list[dict[str, Any]], duration_sec: int
    ) -> tuple[list[TranscriptSegmentContract], TimestampGranularity, dict[str, int]]:
        total_words = 0
        timed_words = 0
        null_words = 0

        parsed_items: list[tuple[str, int | None, int | None, float | None]] = []
        for w in raw_words:
            if not isinstance(w, dict):
                continue
            token = str(w.get("text", w.get("word", w.get("w", "")))).strip()
            if not token:
                continue
            total_words += 1
            raw_s = w.get("start", w.get("start_time_seconds"))
            raw_e = w.get("end", w.get("end_time_seconds"))
            conf_raw = w.get("confidence", w.get("c"))
            conf = float(conf_raw) if isinstance(conf_raw, int | float) else None
            if raw_s is not None and raw_e is not None:
                ws = max(0, int(round(float(raw_s) * 1000)))
                we = max(ws, int(round(float(raw_e) * 1000)))
                timed_words += 1
                parsed_items.append((token, ws, we, conf))
            elif "s" in w and "e" in w and w.get("s") is not None and w.get("e") is not None:
                ws = max(0, int(w["s"]))
                we = max(ws, int(w["e"]))
                timed_words += 1
                parsed_items.append((token, ws, we, conf))
            else:
                null_words += 1
                parsed_items.append((token, None, None, conf))

        segments: list[TranscriptSegmentContract] = []
        current_tokens: list[str] = []
        current_timed: list[WordTiming] = []
        prev_end_ms: int | None = None
        last_emitted_end_ms = 0

        def _flush() -> None:
            nonlocal last_emitted_end_ms
            if not current_tokens:
                return
            if current_timed:
                seg_start = current_timed[0].s
                seg_end = max(seg_start, current_timed[-1].e)
            else:
                seg_start = last_emitted_end_ms
                seg_end = max(seg_start + 500, duration_sec * 1000 if not segments else seg_start + 500)
            last_emitted_end_ms = seg_end
            segments.append(
                TranscriptSegmentContract(
                    seq=len(segments),
                    start_ms=seg_start,
                    end_ms=seg_end,
                    text_codemix=" ".join(current_tokens).strip(),
                    words=list(current_timed) if current_timed else None,
                )
            )
            current_tokens.clear()
            current_timed.clear()

        for token, ws, we, conf in parsed_items:
            if (
                current_tokens
                and ws is not None
                and prev_end_ms is not None
                and (ws - prev_end_ms) >= 800
            ):
                _flush()

            current_tokens.append(token)
            if ws is not None and we is not None:
                current_timed.append(WordTiming(w=token, s=ws, e=we, c=conf))
                prev_end_ms = we

            if len(current_tokens) >= 28 or token.endswith(_SENTENCE_END_CHARS):
                _flush()

        _flush()
        granularity: TimestampGranularity = "word" if timed_words > 0 else "chunk"
        stats = {
            "total_words": total_words,
            "timed_words": timed_words,
            "null_words": null_words,
        }
        return segments, granularity, stats

    def _parse_response_with_stats(
        self, data: dict[str, Any], duration_sec: int
    ) -> tuple[list[TranscriptSegmentContract], TimestampGranularity, dict[str, Any]]:
        segments: list[TranscriptSegmentContract] = []
        granularity: TimestampGranularity = "chunk"
        stats: dict[str, Any] = {"raw_keys": sorted(data.keys())}

        raw_segments = data.get("segments")
        diarized = data.get("diarized_transcript")
        if not raw_segments and isinstance(diarized, dict):
            raw_segments = diarized.get("entries")
        timestamps = data.get("timestamps")
        raw_words_top = data.get("words")

        if isinstance(raw_segments, list) and raw_segments:
            has_words = False
            total_words = 0
            timed_words = 0
            null_words = 0
            for idx, item in enumerate(raw_segments):
                if not isinstance(item, dict):
                    continue
                if "start_ms" in item:
                    start_ms = max(0, int(item["start_ms"]))
                elif item.get("start_time_seconds") is not None:
                    start_ms = max(0, int(round(float(item["start_time_seconds"]) * 1000)))
                else:
                    start_ms = max(0, int(round(float(item.get("start") or 0.0) * 1000)))

                if "end_ms" in item:
                    end_ms = max(start_ms, int(item["end_ms"]))
                elif item.get("end_time_seconds") is not None:
                    end_ms = max(start_ms, int(round(float(item["end_time_seconds"]) * 1000)))
                else:
                    end_ms = max(start_ms, int(round(float(item.get("end") or 0.0) * 1000)))

                raw_words = item.get("words")
                words: list[WordTiming] | None = None
                if isinstance(raw_words, list) and raw_words:
                    built: list[WordTiming] = []
                    for w in raw_words:
                        if not isinstance(w, dict):
                            continue
                        total_words += 1
                        w_text = str(w.get("text", w.get("word", w.get("w", "")))).strip()
                        raw_ws = w.get("s", w.get("start"))
                        raw_we = w.get("e", w.get("end"))
                        if raw_ws is None or raw_we is None:
                            null_words += 1
                            continue
                        if "s" in w and "e" in w:
                            ws, we = max(0, int(w["s"])), max(0, int(w["e"]))
                        else:
                            ws = max(0, int(round(float(raw_ws) * 1000)))
                            we = max(ws, int(round(float(raw_we) * 1000)))
                        timed_words += 1
                        built.append(
                            WordTiming(
                                w=w_text,
                                s=ws,
                                e=max(ws, we),
                                c=w.get("c", w.get("confidence")),
                            )
                        )
                    if built:
                        has_words = True
                        words = built
                text_val = str(item.get("text", item.get("transcript", ""))).strip()
                if not text_val and words:
                    text_val = " ".join(w.w for w in words)
                segments.append(
                    TranscriptSegmentContract(
                        seq=idx,
                        start_ms=start_ms,
                        end_ms=end_ms,
                        speaker=item.get("speaker") or item.get("speaker_id"),
                        text_codemix=text_val,
                        words=words,
                        avg_confidence=item.get("confidence"),
                    )
                )
            granularity = "word" if has_words else "chunk"
            stats.update(
                {
                    "total_words": total_words,
                    "timed_words": timed_words,
                    "null_words": null_words,
                }
            )
            return segments, granularity, stats

        # Handle modern Sarvam saaras:v4 top-level `words: [{text, start|null, end|null}]`
        if isinstance(raw_words_top, list) and raw_words_top:
            grouped, granularity, word_stats = self._group_word_entries(raw_words_top, duration_sec)
            stats.update(word_stats)
            return grouped, granularity, stats

        # Handle legacy REST timestamps object: {"words": [...], "start_time_seconds": [...], "end_time_seconds": [...]}
        if isinstance(timestamps, dict) and timestamps.get("words"):
            word_list = timestamps.get("words") or []
            starts = timestamps.get("start_time_seconds") or []
            ends = timestamps.get("end_time_seconds") or []
            words = []
            null_count = 0
            for w, s_sec, e_sec in zip(word_list, starts, ends, strict=False):
                if s_sec is None or e_sec is None:
                    null_count += 1
                    continue
                ws = max(0, int(round(float(s_sec) * 1000)))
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
            stats.update(
                {
                    "total_words": len(word_list),
                    "timed_words": len(words),
                    "null_words": null_count,
                }
            )
            return segments, "word" if words else "chunk", stats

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
        return segments, "chunk", stats

    def _parse_response_segments(
        self, data: dict[str, Any], duration_sec: int
    ) -> tuple[list[TranscriptSegmentContract], TimestampGranularity]:
        segments, granularity, _stats = self._parse_response_with_stats(data, duration_sec)
        return segments, granularity

    async def _transcribe_batch(
        self,
        client: httpx.AsyncClient,
        audio: MediaRef,
        opts: ASROptions,
        headers: dict[str, str],
    ) -> tuple[dict[str, Any], str]:
        filename, audio_bytes, mime_type = self._read_audio_file(audio)
        payload = self.build_batch_payload(audio, opts)

        # Step 1: Create batch job
        init_resp = await client.post(
            self.BATCH_URL,
            headers=headers,
            json=payload,
            timeout=self.timeout_sec,
        )
        init_resp.raise_for_status()
        init_data = init_resp.json()
        job_id = init_data.get("job_id")
        if not job_id:
            raise RuntimeError(f"Sarvam batch init did not return job_id: {init_data}")

        # Step 2: Request presigned upload URL
        upload_req = await client.post(
            f"{self.BATCH_URL}/upload-files",
            headers=headers,
            json={"job_id": job_id, "files": [filename]},
            timeout=self.timeout_sec,
        )
        upload_req.raise_for_status()
        upload_meta = upload_req.json()
        upload_urls = upload_meta.get("upload_urls") or {}
        entry = upload_urls.get(filename)
        if isinstance(entry, dict):
            upload_url = entry.get("file_url")
            storage_type = str(
                entry.get("storage_container_type") or upload_meta.get("storage_container_type") or ""
            )
        elif isinstance(entry, str):
            upload_url = entry
            storage_type = str(upload_meta.get("storage_container_type") or "")
        else:
            upload_url = None
            storage_type = ""
        if not upload_url:
            raise RuntimeError(f"Sarvam upload-files missing URL for '{filename}': {upload_meta}")

        # Step 3: PUT raw audio bytes to presigned URL (no api-subscription-key)
        put_headers = {"Content-Type": mime_type}
        if "azure" in storage_type.lower() or "blob.core.windows.net" in upload_url.lower():
            put_headers["x-ms-blob-type"] = "BlockBlob"
        put_resp = await client.put(
            upload_url,
            headers=put_headers,
            content=audio_bytes,
            timeout=max(self.timeout_sec, 120.0),
        )
        put_resp.raise_for_status()

        # Step 4: Start the job
        start_resp = await client.post(
            f"{self.BATCH_URL}/{job_id}/start",
            headers=headers,
            json={},
            timeout=self.timeout_sec,
        )
        start_resp.raise_for_status()

        # Step 5: Poll until Completed / PartiallyCompleted / Failed
        deadline = time.monotonic() + self.max_wait_sec
        status_data: dict[str, Any] = {}
        while True:
            st_resp = await client.get(
                f"{self.BATCH_URL}/{job_id}/status",
                headers=headers,
                timeout=self.timeout_sec,
            )
            st_resp.raise_for_status()
            status_data = st_resp.json()
            state = str(status_data.get("job_state", ""))
            if state in {"Completed", "PartiallyCompleted"}:
                break
            if state == "Failed":
                raise RuntimeError(f"Sarvam batch job {job_id} failed: {status_data}")
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"Sarvam batch job {job_id} timed out after {self.max_wait_sec}s (last state: {state})."
                )
            if self.poll_interval_sec > 0:
                await asyncio.sleep(self.poll_interval_sec)

        job_details = status_data.get("job_details") or []
        out_filename: str | None = None
        if job_details and isinstance(job_details[0], dict):
            outputs = job_details[0].get("outputs") or []
            if outputs and isinstance(outputs[0], dict):
                out_filename = outputs[0].get("file_name")
        if not out_filename:
            raise RuntimeError(f"Sarvam batch job {job_id} completed without outputs: {status_data}")

        # Step 6: Request download URL (POST only; GET returns 405) & fetch transcript JSON
        dl_req = await client.post(
            f"{self.BATCH_URL}/download-files",
            headers=headers,
            json={"job_id": job_id, "files": [out_filename]},
            timeout=self.timeout_sec,
        )
        dl_req.raise_for_status()
        dl_meta = dl_req.json()
        dl_urls = dl_meta.get("download_urls") or {}
        dl_entry = dl_urls.get(out_filename)
        dl_url = dl_entry.get("file_url") if isinstance(dl_entry, dict) else dl_entry
        if not dl_url:
            raise RuntimeError(f"Sarvam download-files missing URL for '{out_filename}': {dl_meta}")

        dl_resp = await client.get(dl_url, timeout=self.timeout_sec)
        dl_resp.raise_for_status()
        result_json = dl_resp.json()
        if not isinstance(result_json, dict):
            raise RuntimeError(f"Unexpected Sarvam batch output format: {type(result_json).__name__}")
        result_json.setdefault("job_id", job_id)
        return result_json, str(job_id)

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

        async def _send(client: httpx.AsyncClient) -> tuple[dict[str, Any], str, str | None]:
            if use_batch:
                batch_data, job_id = await self._transcribe_batch(client, audio, opts, headers)
                return batch_data, "batch", job_id

            payload = self.build_rest_payload(opts)
            filename, audio_bytes, mime_type = self._read_audio_file(audio)
            files = {"file": (filename, audio_bytes, mime_type)}
            form_data: dict[str, Any] = {
                "model": payload["model"],
                "mode": payload["mode"],
                "language_code": payload["language_code"],
                "timestamp_granularity": payload["timestamp_granularity"],
            }
            if "keyterms" in payload:
                # Sarvam REST multipart expects keyterms as a JSON-encoded array string
                form_data["keyterms"] = json.dumps(payload["keyterms"])
            resp = await client.post(
                self.REST_URL,
                headers=headers,
                data=form_data,
                files=files,
                timeout=self.timeout_sec,
            )
            resp.raise_for_status()
            rest_data = resp.json()
            return rest_data, "rest", rest_data.get("job_id") or rest_data.get("request_id")

        if self._external_client is not None:
            data, route_used, job_id = await _send(self._external_client)
        else:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                data, route_used, job_id = await _send(client)

        segments, granularity, stats = self._parse_response_with_stats(data, audio.duration_sec)
        est_cost = self.estimate_cost_micros(audio.duration_sec, opts)
        mode, requested_granularity = self._resolve_mode_and_granularity(opts)
        return TranscriptDraft(
            provider=self.id,
            mode=mode,  # type: ignore[arg-type]
            language_code=data.get("language_code") or opts.language_code,
            timestamp_granularity=granularity,
            diarized=bool(opts.diarize and route_used == "batch"),
            segments=segments,
            cost_usd_micros=est_cost,
            metadata={
                "route": route_used,
                "job_id": job_id,
                "requested_granularity": requested_granularity,
                "keyterms_count": len(self.normalize_keyterms(opts.keyterms)),
                **stats,
            },
        )


class GeminiASRAdapter:
    """Multimodal Gemini ASR adapter (``gemini-3.5-flash`` / ``gemini-3-pro``).

    Sends inline base64 audio up to 15 MB, or uses the 2-step resumable Gemini Files API
    for larger recordings with best-effort DELETE cleanup after transcription.
    """

    supports_keyterms = True
    supports_diarization = True
    max_sync_duration_sec = 10_800  # 3 hours
    INLINE_MAX_BYTES = 15 * 1024 * 1024
    FILES_UPLOAD_URL = "https://generativelanguage.googleapis.com/upload/v1beta/files"
    FILES_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(
        self,
        api_key: str,
        *,
        model: str = "gemini-3.5-flash",
        client: httpx.AsyncClient | None = None,
        timeout_sec: float = 120.0,
        poll_interval_sec: float = 1.0,
        max_poll_wait_sec: float = 120.0,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.id = model
        self._external_client = client
        self.timeout_sec = timeout_sec
        self.poll_interval_sec = poll_interval_sec
        self.max_poll_wait_sec = max_poll_wait_sec

    def is_available(self) -> bool:
        return bool(self.api_key)

    def estimate_cost_micros(self, duration_sec: int, opts: ASROptions) -> int:
        _ = opts
        hours = max(duration_sec / 3600.0, 1.0 / 3600.0)
        usd_per_hr = 0.25 if "pro" in self.model else 0.08
        return int(math.ceil(hours * usd_per_hr * 1_000_000))

    @staticmethod
    def _parse_segment_json(
        raw_text: str,
        duration_sec: int,
        *,
        expect_json: bool = True,
    ) -> list[TranscriptSegmentContract]:
        cleaned = raw_text.strip()
        if not cleaned:
            if expect_json:
                raise RuntimeError("Gemini returned empty transcript output.")
            return []
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if len(lines) >= 2:
                cleaned = "\n".join(
                    ln for ln in lines[1:] if not ln.strip().startswith("```")
                ).strip()
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            if expect_json:
                raise RuntimeError("Gemini returned incomplete or malformed JSON transcript.") from exc
            parsed = None

        raw_list: list[Any] | None = None
        if isinstance(parsed, list):
            raw_list = parsed
        elif isinstance(parsed, dict) and isinstance(parsed.get("segments"), list):
            raw_list = parsed["segments"]

        if raw_list is not None:
            segments: list[TranscriptSegmentContract] = []
            for item in raw_list:
                if not isinstance(item, dict):
                    continue
                txt = str(item.get("text") or item.get("text_codemix") or "").strip()
                if not txt:
                    continue
                start_ms = max(0, int(item.get("start_ms", 0)))
                end_ms = max(start_ms, int(item.get("end_ms", start_ms + 1000)))
                speaker_raw = item.get("speaker")
                segments.append(
                    TranscriptSegmentContract(
                        seq=len(segments),
                        start_ms=start_ms,
                        end_ms=end_ms,
                        speaker=str(speaker_raw) if speaker_raw else None,
                        text_codemix=txt,
                    )
                )
            if segments:
                return segments
            if expect_json:
                raise RuntimeError("Gemini returned JSON without valid transcript segments.")
        elif expect_json:
            raise RuntimeError("Gemini returned unexpected JSON shape for transcript segments.")

        return [
            TranscriptSegmentContract(
                seq=0,
                start_ms=0,
                end_ms=max(1000, duration_sec * 1000),
                text_codemix=raw_text.strip(),
            )
        ]

    async def _upload_resumable(
        self,
        client: httpx.AsyncClient,
        audio_path: Path,
        audio_bytes: bytes,
        mime_type: str,
        headers: dict[str, str],
    ) -> tuple[str, str | None]:
        """Execute 2-step Gemini resumable Files API upload; returns ``(file_uri, file_name)``."""
        start_headers = {
            **headers,
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(len(audio_bytes)),
            "X-Goog-Upload-Header-Content-Type": mime_type,
            "Content-Type": "application/json",
        }
        start_resp = await client.post(
            self.FILES_UPLOAD_URL,
            headers=start_headers,
            json={"file": {"display_name": audio_path.name}},
            timeout=self.timeout_sec,
        )
        start_resp.raise_for_status()
        upload_url = start_resp.headers.get("x-goog-upload-url")
        if not upload_url:
            raise RuntimeError("Gemini Files API start response missing x-goog-upload-url header.")

        finalize_headers = {
            "Content-Length": str(len(audio_bytes)),
            "X-Goog-Upload-Offset": "0",
            "X-Goog-Upload-Command": "upload, finalize",
            "Content-Type": mime_type,
        }
        fin_resp = await client.post(
            upload_url,
            headers=finalize_headers,
            content=audio_bytes,
            timeout=max(self.timeout_sec, 300.0),
        )
        fin_resp.raise_for_status()
        meta = fin_resp.json().get("file") or {}
        file_uri = meta.get("uri")
        file_name = meta.get("name")
        if not file_uri:
            raise RuntimeError(f"Gemini Files API finalize response missing file.uri: {fin_resp.text}")
        file_name_str = str(file_name) if file_name else None
        state = str(meta.get("state") or "ACTIVE").upper()
        if state == "FAILED":
            if file_name_str:
                with contextlib.suppress(Exception):
                    await client.delete(
                        f"{self.FILES_BASE_URL}/{file_name_str}",
                        headers=headers,
                        timeout=30.0,
                    )
            raise RuntimeError(f"Gemini uploaded file processing failed: {meta}")
        if state == "PROCESSING" and file_name_str:
            deadline = time.monotonic() + self.max_poll_wait_sec
            try:
                while state == "PROCESSING":
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            f"Gemini uploaded file {file_name_str} stayed PROCESSING past {self.max_poll_wait_sec}s."
                        )
                    if self.poll_interval_sec > 0:
                        await asyncio.sleep(self.poll_interval_sec)
                    poll_resp = await client.get(
                        f"{self.FILES_BASE_URL}/{file_name_str}",
                        headers=headers,
                        timeout=30.0,
                    )
                    poll_resp.raise_for_status()
                    poll_data = poll_resp.json()
                    poll_meta = poll_data.get("file") if isinstance(poll_data.get("file"), dict) else poll_data
                    state = str(poll_meta.get("state") or "").upper()
                    if poll_meta.get("uri"):
                        file_uri = poll_meta["uri"]
                    if state == "FAILED":
                        raise RuntimeError(f"Gemini uploaded file processing failed: {poll_meta}")
                    if state not in {"ACTIVE", "PROCESSING"}:
                        raise RuntimeError(f"Gemini uploaded file entered unexpected state '{state}'.")
            except BaseException:
                with contextlib.suppress(Exception):
                    await client.delete(
                        f"{self.FILES_BASE_URL}/{file_name_str}",
                        headers=headers,
                        timeout=30.0,
                    )
                raise
        return str(file_uri), file_name_str

    async def transcribe(self, audio: MediaRef, opts: ASROptions) -> TranscriptDraft:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        if not audio.local_path:
            raise RuntimeError("GeminiASRAdapter requires audio.local_path to an existing audio file.")
        audio_path = Path(audio.local_path)
        if not audio_path.is_file():
            raise RuntimeError(f"GeminiASRAdapter audio file not found: {audio_path}")

        audio_bytes = audio_path.read_bytes()
        mime_type = _infer_audio_mime(audio_path.name)
        keyterms_note = (
            f" Key terms to preserve accurately: {', '.join(opts.keyterms[:50])}."
            if opts.keyterms
            else ""
        )
        diarize_note = " Label speakers when voices change." if opts.diarize else ""
        lang_hint = (
            f" Expected language: {opts.language_code}."
            if opts.language_code and opts.language_code != "unknown"
            else ""
        )
        prompt = (
            f"Transcribe the attached audio in '{opts.mode}' mode.{lang_hint}{keyterms_note}"
            f"{diarize_note} Preserve code-mixed English, Tamil, Hindi, and Sanskrit phrases accurately. "
            "Return ONLY a JSON array of objects with keys: start_ms (int), end_ms (int), "
            "speaker (string or null), text (string)."
        )
        headers = {"x-goog-api-key": self.api_key}
        gen_url = f"{self.FILES_BASE_URL}/models/{self.model}:generateContent"

        async def _run(client: httpx.AsyncClient) -> tuple[dict[str, Any], str]:
            uploaded_name: str | None = None
            try:
                if len(audio_bytes) <= self.INLINE_MAX_BYTES:
                    media_part: dict[str, Any] = {
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": base64.b64encode(audio_bytes).decode("ascii"),
                        }
                    }
                    upload_mode = "inline"
                else:
                    file_uri, uploaded_name = await self._upload_resumable(
                        client, audio_path, audio_bytes, mime_type, headers
                    )
                    media_part = {"file_data": {"mime_type": mime_type, "file_uri": file_uri}}
                    upload_mode = "files_api"

                body = {
                    "contents": [{"parts": [media_part, {"text": prompt}]}],
                    "generationConfig": {
                        "temperature": 0.1,
                        "responseMimeType": "application/json",
                    },
                }
                resp = await client.post(
                    gen_url, headers=headers, json=body, timeout=self.timeout_sec
                )
                resp.raise_for_status()
                return resp.json(), upload_mode
            finally:
                if uploaded_name:
                    with contextlib.suppress(Exception):
                        await client.delete(
                            f"{self.FILES_BASE_URL}/{uploaded_name}",
                            headers=headers,
                            timeout=30.0,
                        )

        if self._external_client is not None:
            data, upload_mode = await _run(self._external_client)
        else:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                data, upload_mode = await _run(client)

        candidate = (data.get("candidates") or [{}])[0]
        finish_reason = str(candidate.get("finishReason") or "").upper()
        if finish_reason == "MAX_TOKENS":
            raise RuntimeError("Gemini transcript output truncated (finishReason=MAX_TOKENS).")
        text_out = (
            candidate.get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
            .strip()
        )
        segments = self._parse_segment_json(text_out, audio.duration_sec, expect_json=True)
        return TranscriptDraft(
            provider=self.id,
            mode=opts.mode,
            language_code=opts.language_code,
            timestamp_granularity="chunk",
            diarized=opts.diarize,
            segments=segments,
            cost_usd_micros=self.estimate_cost_micros(audio.duration_sec, opts),
            metadata={"model": self.model, "upload_mode": upload_mode, "audio_bytes": len(audio_bytes)},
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
