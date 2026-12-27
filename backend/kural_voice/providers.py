"""Live HTTP provider adapters & audio slicing for decoupled ``kural_voice``.

HARD BOUNDARY: imports ONLY stdlib, third-party, and ``kural_core.contracts``.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import io
import re
import shutil
import tempfile
import time
import wave
from pathlib import Path
from typing import Any

import httpx

from kural_core.contracts import MediaRef

SARVAM_TTS_MAX_CHARS = 2500
FISH_TTS_MAX_CHARS = 4000
ELEVENLABS_MAX_CHUNK_SEC = 300.0  # Voice Changer v2 accepts <= 5 minutes per request
# Premade George voice (works on free and paid ElevenLabs API plans; library voices return 402 on free).
DEFAULT_ELEVENLABS_VOICE_ID = "JBFqnCBsd6RMkjVDRZzb"

_ELEVENLABS_ACCENT_ALIASES: dict[str, str] = {
    "us": "american",
    "en-us": "american",
    "en_us": "american",
    "american": "american",
    "uk": "british",
    "gb": "british",
    "en-gb": "british",
    "en_gb": "british",
    "british": "british",
    "au": "australian",
    "en-au": "australian",
    "australian": "australian",
    "ca": "canadian",
    "en-ca": "canadian",
    "canadian": "canadian",
    "in": "indian",
    "en-in": "indian",
    "indian": "indian",
    "ng": "nigerian",
    "nigerian": "nigerian",
    "scottish": "scottish",
    "za": "south_african",
    "en-za": "south_african",
    "south_african": "south_african",
    "south african": "south_african",
}


def normalize_elevenlabs_accent(raw: Any) -> str | None:
    """Map UI/BCP-47 accent labels onto ElevenLabs Voice Changer v2 enum values."""
    if raw is None:
        return None
    cleaned = str(raw).strip().lower()
    if not cleaned:
        return None
    return _ELEVENLABS_ACCENT_ALIASES.get(cleaned)

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.?!।\n])\s+")


class PartialProviderUsageError(RuntimeError):
    """Raised when a chunked voice synthesis fails after completing >=1 paid chunk."""

    def __init__(
        self,
        message: str,
        *,
        completed_chunks: int,
        total_chunks: int,
        completed_duration_sec: float | None = None,
        total_duration_sec: float | None = None,
    ) -> None:
        super().__init__(message)
        self.completed_chunks = completed_chunks
        self.total_chunks = max(1, total_chunks)
        self.completed_duration_sec = completed_duration_sec
        self.total_duration_sec = total_duration_sec

    @property
    def completed_ratio(self) -> float:
        if (
            self.completed_duration_sec is not None
            and self.total_duration_sec is not None
            and self.total_duration_sec > 0
        ):
            return max(0.0, min(1.0, self.completed_duration_sec / self.total_duration_sec))
        return max(0.0, min(1.0, self.completed_chunks / self.total_chunks))


def split_text_chunks(text: str, max_chars: int) -> list[str]:
    """Split text into ordered chunks of at most ``max_chars`` without truncating content."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    current = ""
    for piece in _SENTENCE_SPLIT_RE.split(cleaned):
        if not piece:
            continue
        if len(piece) > max_chars:
            # Break long sentence cleanly on whitespace, or hard-slice unbreakable tokens.
            words = piece.split()
            for word in words:
                candidate = f"{current} {word}".strip() if current else word
                if len(candidate) <= max_chars:
                    current = candidate
                else:
                    if current:
                        chunks.append(current)
                        current = ""
                    if len(word) > max_chars:
                        for i in range(0, len(word), max_chars):
                            sub = word[i : i + max_chars]
                            if len(sub) == max_chars:
                                chunks.append(sub)
                            else:
                                current = sub
                    else:
                        current = word
            continue
        candidate = f"{current} {piece}".strip() if current else piece
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = piece
    if current:
        chunks.append(current)
    return chunks


def _concat_wav_bytes(parts: list[bytes]) -> bytes:
    """Stitch homogeneous PCM WAV byte payloads without dropping frames."""
    if len(parts) == 1:
        return parts[0]
    buf = io.BytesIO()
    params = None
    with wave.open(buf, "wb") as out_wav:
        for raw in parts:
            with wave.open(io.BytesIO(raw), "rb") as in_wav:
                if params is None:
                    params = in_wav.getparams()
                    out_wav.setparams(params)
                out_wav.writeframes(in_wav.readframes(in_wav.getnframes()))
    return buf.getvalue()


async def _concat_mp3_chunks(parts: list[bytes]) -> bytes:
    """Concatenate MP3 segments in order using ffmpeg concat demuxer (or byte join fallback)."""
    if len(parts) == 1:
        return parts[0]
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return b"".join(parts)
    with tempfile.TemporaryDirectory(prefix="kural_mp3cat_") as tmpdir:
        tmp_path = Path(tmpdir)
        list_lines: list[str] = []
        for idx, data in enumerate(parts):
            seg_path = tmp_path / f"part_{idx:03d}.mp3"
            seg_path.write_bytes(data)
            list_lines.append(f"file '{seg_path.as_posix()}'")
        list_file = tmp_path / "list.txt"
        list_file.write_text("\n".join(list_lines), encoding="utf-8")
        out_file = tmp_path / "merged.mp3"
        proc = await asyncio.create_subprocess_exec(
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-c",
            "copy",
            str(out_file),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            await asyncio.wait_for(proc.communicate(), timeout=60.0)
        except (TimeoutError, asyncio.CancelledError):
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
            raise
        if proc.returncode == 0 and out_file.is_file():
            return out_file.read_bytes()
    return b"".join(parts)


async def extract_audio_slice(
    src_path: Path,
    out_path: Path,
    *,
    start_ms: int = 0,
    duration_sec: float = 30.0,
    timeout_sec: float = 60.0,
) -> Path:
    """Slice an audio segment with ``ffmpeg`` without invoking a shell."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not installed on PATH.")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    start_sec = max(0.0, start_ms / 1000.0)
    safe_dur = max(1.0, float(duration_sec))
    proc = await asyncio.create_subprocess_exec(
        ffmpeg,
        "-y",
        "-ss",
        f"{start_sec:.3f}",
        "-i",
        str(src_path),
        "-t",
        f"{safe_dur:.3f}",
        "-vn",
        "-ac",
        "1",
        "-ar",
        "44100",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "128k",
        str(out_path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        _stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
    except (TimeoutError, asyncio.CancelledError):
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        await proc.wait()
        with contextlib.suppress(OSError):
            out_path.unlink(missing_ok=True)
        raise
    if proc.returncode != 0 or not out_path.is_file():
        with contextlib.suppress(OSError):
            out_path.unlink(missing_ok=True)
        raise RuntimeError(
            f"ffmpeg audio slice failed ({proc.returncode}): {stderr_b.decode('utf-8', 'replace')[:300]}"
        )
    return out_path


class ElevenLabsVoiceChangerClient:
    """ElevenLabs Voice Changer v2 (``eleven_voice_changer_v2``) HTTP adapter.

    UI sliders represent *preservation* for melody/cadence (100% = keep source intact),
    whereas Voice Changer v2 defines ``melody_strength``/``cadence_strength`` from ``0``
    (follow source) to ``1`` (adopt target), so values are inverted accordingly.
    """

    BASE_URL = "https://api.elevenlabs.io/v1/voice-changer"
    MODEL_ID = "eleven_voice_changer_v2"

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_sec: float = 120.0,
    ) -> None:
        self.api_key = api_key
        self._client = client
        self.timeout_sec = timeout_sec

    async def convert(
        self,
        audio_bytes: bytes,
        filename: str,
        params: dict[str, Any],
    ) -> tuple[bytes, str]:
        voice_id = str(params.get("voice_id") or DEFAULT_ELEVENLABS_VOICE_ID)
        accent_strength = max(0, min(100, int(params.get("accent_strength", 65)))) / 100.0
        melody_keep = max(0, min(100, int(params.get("melody_preservation", 80)))) / 100.0
        cadence_keep = max(0, min(100, int(params.get("cadence_preservation", 85)))) / 100.0

        url = f"{self.BASE_URL}/{voice_id}?output_format=mp3_44100_128"
        headers = {"xi-api-key": self.api_key}
        form_data: dict[str, str] = {
            "model_id": self.MODEL_ID,
            "voice_changer_mode": "speech",
            "accent_strength": f"{accent_strength:.2f}",
            "melody_strength": f"{round(1.0 - melody_keep, 2):.2f}",
            "cadence_strength": f"{round(1.0 - cadence_keep, 2):.2f}",
            "remove_background_noise": str(bool(params.get("remove_background_noise", False))).lower(),
        }
        normalized_accent = normalize_elevenlabs_accent(params.get("target_accent"))
        if normalized_accent:
            form_data["target_accent"] = normalized_accent
        files = {"audio": (filename, audio_bytes, "audio/mpeg")}

        if self._client is not None:
            resp = await self._client.post(
                url, headers=headers, data=form_data, files=files, timeout=self.timeout_sec
            )
        else:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.post(url, headers=headers, data=form_data, files=files)
        resp.raise_for_status()
        return resp.content, "mp3"


class SarvamDubClient:
    """Sarvam Bulbul v3 Indic TTS/dubbing HTTP adapter with ordered chunk stitching."""

    TTS_URL = "https://api.sarvam.ai/text-to-speech"

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_sec: float = 90.0,
    ) -> None:
        self.api_key = api_key
        self._client = client
        self.timeout_sec = timeout_sec

    async def _synthesize_one(
        self,
        client: httpx.AsyncClient,
        chunk: str,
        language_code: str,
        opts: dict[str, Any],
    ) -> bytes:
        raw_pace = float(opts.get("pace", 1.0))
        pace = max(0.5, min(2.0, raw_pace))
        speaker = str(opts.get("speaker") or "shubh").strip().lower() or "shubh"
        payload = {
            "text": chunk,
            "language_code": language_code or "hi-IN",
            "model": str(opts.get("model") or "bulbul:v3"),
            "speaker": speaker,
            "pace": pace,
            "enable_preprocessing": True,
        }
        headers = {"api-subscription-key": self.api_key}
        resp = await client.post(
            self.TTS_URL, headers=headers, json=payload, timeout=self.timeout_sec
        )
        resp.raise_for_status()
        audios = resp.json().get("audios") or []
        if not audios:
            raise RuntimeError("Sarvam TTS response missing 'audios' array.")
        return base64.b64decode(audios[0])

    async def synthesize(
        self,
        text: str,
        *,
        language_code: str = "hi-IN",
        params: dict[str, Any] | None = None,
    ) -> tuple[bytes, str]:
        opts = params or {}
        chunks = split_text_chunks(text, SARVAM_TTS_MAX_CHARS)
        if not chunks:
            raise RuntimeError("Sarvam TTS requires non-empty text.")

        wav_parts: list[bytes] = []
        if self._client is not None:
            for idx, ch in enumerate(chunks):
                try:
                    wav_parts.append(await self._synthesize_one(self._client, ch, language_code, opts))
                except Exception as exc:
                    if idx > 0:
                        raise PartialProviderUsageError(
                            f"Sarvam chunk {idx + 1}/{len(chunks)} failed: {exc}",
                            completed_chunks=idx,
                            total_chunks=len(chunks),
                        ) from exc
                    raise
        else:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                for idx, ch in enumerate(chunks):
                    try:
                        wav_parts.append(await self._synthesize_one(client, ch, language_code, opts))
                    except Exception as exc:
                        if idx > 0:
                            raise PartialProviderUsageError(
                                f"Sarvam chunk {idx + 1}/{len(chunks)} failed: {exc}",
                                completed_chunks=idx,
                                total_chunks=len(chunks),
                            ) from exc
                        raise
        return _concat_wav_bytes(wav_parts), "wav"


class KrispAccentClient:
    """Krisp English accent conversion HTTP adapter."""

    API_URL = "https://api.krisp.ai/v1/accent-conversion"

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_sec: float = 120.0,
    ) -> None:
        self.api_key = api_key
        self._client = client
        self.timeout_sec = timeout_sec

    async def convert(self, audio_bytes: bytes, filename: str) -> tuple[bytes, str]:
        headers = {"Authorization": f"Bearer {self.api_key}"}
        files = {"audio": (filename, audio_bytes, "audio/mpeg")}
        if self._client is not None:
            resp = await self._client.post(
                self.API_URL, headers=headers, files=files, timeout=self.timeout_sec
            )
        else:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.post(self.API_URL, headers=headers, files=files)
        resp.raise_for_status()
        return resp.content, "wav"


class FishAudioS2Client:
    """Fish Audio S2.1 Pro voice-cloning TTS adapter with ordered chunk stitching."""

    API_URL = "https://api.fish.audio/v1/tts"

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_sec: float = 90.0,
    ) -> None:
        self.api_key = api_key
        self._client = client
        self.timeout_sec = timeout_sec

    async def _synthesize_one(
        self, client: httpx.AsyncClient, chunk: str, opts: dict[str, Any]
    ) -> bytes:
        payload: dict[str, Any] = {
            "text": chunk,
            "model": "s2.1-pro",
            "format": "mp3",
        }
        if opts.get("reference_id"):
            payload["reference_id"] = str(opts["reference_id"])
        headers = {"Authorization": f"Bearer {self.api_key}"}
        resp = await client.post(
            self.API_URL, headers=headers, json=payload, timeout=self.timeout_sec
        )
        resp.raise_for_status()
        return resp.content

    async def synthesize(
        self,
        text: str,
        params: dict[str, Any] | None = None,
    ) -> tuple[bytes, str]:
        opts = params or {}
        chunks = split_text_chunks(text, FISH_TTS_MAX_CHARS)
        if not chunks:
            raise RuntimeError("Fish Audio TTS requires non-empty text.")

        mp3_parts: list[bytes] = []
        if self._client is not None:
            for idx, ch in enumerate(chunks):
                try:
                    mp3_parts.append(await self._synthesize_one(self._client, ch, opts))
                except Exception as exc:
                    if idx > 0:
                        raise PartialProviderUsageError(
                            f"Fish Audio chunk {idx + 1}/{len(chunks)} failed: {exc}",
                            completed_chunks=idx,
                            total_chunks=len(chunks),
                        ) from exc
                    raise
        else:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                for idx, ch in enumerate(chunks):
                    try:
                        mp3_parts.append(await self._synthesize_one(client, ch, opts))
                    except Exception as exc:
                        if idx > 0:
                            raise PartialProviderUsageError(
                                f"Fish Audio chunk {idx + 1}/{len(chunks)} failed: {exc}",
                                completed_chunks=idx,
                                total_chunks=len(chunks),
                            ) from exc
                        raise
        return await _concat_mp3_chunks(mp3_parts), "mp3"


class TalkingHeadPreFilter:
    """Estimates talking-head frame share so GPU lip-sync skips slides and b-roll."""

    @staticmethod
    def effective_ratio(params: dict[str, Any]) -> float:
        raw = params.get("talking_head_ratio", 0.60)
        try:
            ratio = float(raw)
        except (TypeError, ValueError):
            ratio = 0.60
        return max(0.05, min(1.0, ratio))

    @classmethod
    def should_run_lipsync(cls, params: dict[str, Any], *, min_ratio: float = 0.10) -> bool:
        return cls.effective_ratio(params) >= min_ratio


class MuseTalkModalClient:
    """Opt-in serverless Modal/RunPod MuseTalk 1.5 lip-sync adapter."""

    def __init__(
        self,
        token_id: str,
        token_secret: str,
        *,
        endpoint_url: str = "https://kural-musetalk.modal.run/lipsync",
        client: httpx.AsyncClient | None = None,
        timeout_sec: float = 300.0,
    ) -> None:
        self.token_id = token_id
        self.token_secret = token_secret
        self.endpoint_url = endpoint_url
        self._client = client
        self.timeout_sec = timeout_sec

    async def render(
        self,
        *,
        audio_bytes: bytes,
        video_url: str | None,
        talking_head_ratio: float,
    ) -> tuple[bytes, str]:
        headers = {"Authorization": f"Bearer {self.token_id}:{self.token_secret}"}
        files = {"audio": ("voice.mp3", audio_bytes, "audio/mpeg")}
        data = {
            "video_url": video_url or "",
            "talking_head_ratio": f"{talking_head_ratio:.2f}",
        }
        if self._client is not None:
            resp = await self._client.post(
                self.endpoint_url, headers=headers, data=data, files=files, timeout=self.timeout_sec
            )
        else:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.post(self.endpoint_url, headers=headers, data=data, files=files)
        resp.raise_for_status()
        return resp.content, "mp4"


class HeyGenVideoClient:
    """Turnkey commercial HeyGen video translate/lip-sync adapter (submit -> poll -> download)."""

    API_URL = "https://api.heygen.com/v2/video_translate"

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_sec: float = 300.0,
        poll_interval_sec: float = 2.0,
        max_wait_sec: float = 300.0,
    ) -> None:
        self.api_key = api_key
        self._client = client
        self.timeout_sec = timeout_sec
        self.poll_interval_sec = poll_interval_sec
        self.max_wait_sec = max_wait_sec

    async def _run(
        self,
        client: httpx.AsyncClient,
        *,
        video_url: str,
        target_language: str,
        precision: bool,
    ) -> tuple[bytes, str]:
        headers = {"X-Api-Key": self.api_key}
        payload = {
            "video_url": video_url,
            "output_language": target_language,
            "mode": "quality" if precision else "speed",
        }
        submit_resp = await client.post(
            self.API_URL, headers=headers, json=payload, timeout=self.timeout_sec
        )
        submit_resp.raise_for_status()
        submit_data = submit_resp.json().get("data") or {}
        translate_id = submit_data.get("video_translate_id")
        if not translate_id:
            raise RuntimeError(f"HeyGen submit response missing data.video_translate_id: {submit_resp.text}")

        deadline = time.monotonic() + self.max_wait_sec
        result_url: str | None = None
        while True:
            poll_resp = await client.get(
                f"{self.API_URL}/{translate_id}",
                headers=headers,
                timeout=self.timeout_sec,
            )
            poll_resp.raise_for_status()
            poll_data = poll_resp.json().get("data") or {}
            state = str(poll_data.get("status") or "").lower()
            if state in {"success", "completed"}:
                result_url = poll_data.get("url") or poll_data.get("video_url")
                break
            if state == "failed":
                raise RuntimeError(f"HeyGen video_translate {translate_id} failed: {poll_data}")
            if time.monotonic() >= deadline:
                raise TimeoutError(
                    f"HeyGen video_translate {translate_id} timed out after {self.max_wait_sec}s (last status: {state})."
                )
            if self.poll_interval_sec > 0:
                await asyncio.sleep(self.poll_interval_sec)

        if not result_url:
            raise RuntimeError(f"HeyGen video_translate {translate_id} completed without download URL.")
        dl_resp = await client.get(str(result_url), timeout=self.timeout_sec)
        dl_resp.raise_for_status()
        return dl_resp.content, "mp4"

    async def render(
        self,
        *,
        video_url: str | None,
        target_language: str = "English",
        precision: bool = False,
    ) -> tuple[bytes, str]:
        if not video_url:
            raise RuntimeError("HeyGen requires a bounded video_url.")
        if self._client is not None:
            return await self._run(
                self._client,
                video_url=video_url,
                target_language=target_language,
                precision=precision,
            )
        async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
            return await self._run(
                client,
                video_url=video_url,
                target_language=target_language,
                precision=precision,
            )


class VoiceProviderDispatcher:
    """Dispatches voice/lip-sync calls to live vendor APIs only when keys and inputs exist."""

    def __init__(
        self,
        provider_keys: dict[str, str] | None = None,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._keys = dict(provider_keys or {})
        self._client = http_client

    def has_live_heygen(self) -> bool:
        return bool(self._keys.get("heygen"))

    @staticmethod
    def resolve_heygen_video_url(
        media_ref: MediaRef | None,
        params: dict[str, Any],
        *,
        is_preview: bool,
        requested_duration_sec: float | None,
    ) -> str:
        """Select a range-matched video URL for HeyGen so previews never reuse/bill full videos."""
        video_url = media_ref.remote_url if media_ref is not None else None
        full_dur = float(media_ref.duration_sec) if media_ref is not None else 0.0
        is_subrange = (
            requested_duration_sec is not None
            and full_dur > 0
            and requested_duration_sec < full_dur - 1.0
        )
        if is_preview:
            preview_clip = params.get("preview_clipped_video_url") or params.get("clipped_video_url")
            if preview_clip:
                return str(preview_clip)
            raise RuntimeError(
                "HeyGen requires a preview_clipped_video_url (or clipped_video_url) for previews "
                "so full-length videos are never billed unintentionally."
            )
        if is_subrange:
            full_clip = params.get("full_clipped_video_url")
            if full_clip:
                return str(full_clip)
            raise RuntimeError(
                "HeyGen requires a full_clipped_video_url for sub-range renders "
                "(preview clips are never reused for longer ranges)."
            )
        if not video_url:
            raise RuntimeError("HeyGen requires a valid video_url.")
        return str(video_url)

    async def synthesize_audio(
        self,
        audio_provider: str,
        *,
        job_id: str,
        audio_bytes: bytes | None,
        filename: str,
        transcript_text: str,
        language_code: str,
        params: dict[str, Any],
        is_preview: bool,
        source_path: Path | None = None,
        range_start_ms: int = 0,
        duration_sec: float | None = None,
    ) -> tuple[bytes, str, bool]:
        """Return ``(content_bytes, file_ext, used_live_api)``."""
        if audio_provider == "elevenlabs_vc_v2" and self._keys.get("elevenlabs"):
            if not audio_bytes and not (source_path is not None and source_path.is_file()):
                raise ValueError(
                    "ElevenLabs Voice Changer requires cached source audio for this video. "
                    "Upload an audio/video file or run a render/daemon download first."
                )
            client = ElevenLabsVoiceChangerClient(
                self._keys["elevenlabs"], client=self._client
            )
            if (
                source_path is not None
                and source_path.is_file()
                and duration_sec is not None
                and duration_sec > ELEVENLABS_MAX_CHUNK_SEC
            ):
                # Voice Changer v2 caps individual uploads at 5 minutes; chunk and re-stitch.
                mp3_parts: list[bytes] = []
                total_chunks = max(
                    1,
                    int((float(duration_sec) + ELEVENLABS_MAX_CHUNK_SEC - 1e-6) // ELEVENLABS_MAX_CHUNK_SEC),
                )
                with tempfile.TemporaryDirectory(prefix="kural_elchunk_") as tmpdir:
                    cursor_ms = range_start_ms
                    remaining = float(duration_sec)
                    idx = 0
                    while remaining > 0.0:
                        chunk_dur = min(ELEVENLABS_MAX_CHUNK_SEC, remaining)
                        slice_path = Path(tmpdir) / f"chunk_{idx:03d}.mp3"
                        await extract_audio_slice(
                            source_path,
                            slice_path,
                            start_ms=cursor_ms,
                            duration_sec=chunk_dur,
                        )
                        try:
                            part_bytes, _ext = await client.convert(
                                slice_path.read_bytes(), f"{job_id}_c{idx:03d}.mp3", params
                            )
                        except Exception as exc:
                            if idx > 0:
                                completed_dur = float(duration_sec) - remaining
                                raise PartialProviderUsageError(
                                    f"ElevenLabs chunk {idx + 1}/{total_chunks} failed: {exc}",
                                    completed_chunks=idx,
                                    total_chunks=total_chunks,
                                    completed_duration_sec=completed_dur,
                                    total_duration_sec=float(duration_sec),
                                ) from exc
                            raise
                        mp3_parts.append(part_bytes)
                        cursor_ms += int(round(chunk_dur * 1000))
                        remaining -= chunk_dur
                        idx += 1
                return await _concat_mp3_chunks(mp3_parts), "mp3", True
            if audio_bytes is None:
                raise ValueError(
                    "ElevenLabs Voice Changer requires cached source audio for this video. "
                    "Upload an audio/video file or run a render/daemon download first."
                )
            content, ext = await client.convert(audio_bytes, filename, params)
            return content, ext, True

        if audio_provider == "sarvam_dub" and self._keys.get("sarvam"):
            if not transcript_text.strip():
                raise ValueError(
                    "Sarvam Dub requires a transcript for this video. Run transcription first."
                )
            client = SarvamDubClient(self._keys["sarvam"], client=self._client)
            content, ext = await client.synthesize(
                transcript_text, language_code=language_code or "hi-IN", params=params
            )
            return content, ext, True

        if audio_provider == "krisp_ac" and self._keys.get("krisp"):
            if not audio_bytes:
                raise ValueError(
                    "Krisp Accent Conversion requires cached source audio for this video. "
                    "Upload an audio/video file or run a render/daemon download first."
                )
            client = KrispAccentClient(self._keys["krisp"], client=self._client)
            content, ext = await client.convert(audio_bytes, filename)
            return content, ext, True

        if audio_provider == "fish_s2_pro" and self._keys.get("fish"):
            if not transcript_text.strip():
                raise ValueError(
                    "Fish Audio S2.1 Pro requires a transcript for this video. Run transcription first."
                )
            client = FishAudioS2Client(self._keys["fish"], client=self._client)
            content, ext = await client.synthesize(transcript_text, params=params)
            return content, ext, True

        kind = "PREVIEW" if is_preview else "OUTPUT"
        placeholder = f"KURAL_VOICE_{kind}:{job_id}:{audio_provider}:offline".encode()
        return placeholder, "m4a", False

    async def synthesize_lipsync(
        self,
        lipsync_provider: str,
        *,
        job_id: str,
        audio_bytes: bytes,
        media_ref: MediaRef | None,
        params: dict[str, Any],
        is_preview: bool = False,
        requested_duration_sec: float | None = None,
    ) -> tuple[bytes, str, bool]:
        """Return ``(content_bytes, file_ext, used_live_api)``."""
        ratio = TalkingHeadPreFilter.effective_ratio(params)
        if not TalkingHeadPreFilter.should_run_lipsync(params):
            return audio_bytes, "m4a", False

        video_url = media_ref.remote_url if media_ref is not None else None
        if (
            lipsync_provider == "musetalk_1_5"
            and self._keys.get("modal_token_id")
            and self._keys.get("modal_token_secret")
        ):
            client = MuseTalkModalClient(
                self._keys["modal_token_id"],
                self._keys["modal_token_secret"],
                client=self._client,
            )
            content, ext = await client.render(
                audio_bytes=audio_bytes,
                video_url=video_url,
                talking_head_ratio=ratio,
            )
            return content, ext, True

        if lipsync_provider == "heygen" and self._keys.get("heygen"):
            selected_url = self.resolve_heygen_video_url(
                media_ref,
                params,
                is_preview=is_preview,
                requested_duration_sec=requested_duration_sec,
            )
            client = HeyGenVideoClient(self._keys["heygen"], client=self._client)
            content, ext = await client.render(
                video_url=selected_url,
                target_language=str(params.get("target_language") or "English"),
                precision=bool(params.get("heygen_precision", False)),
            )
            return content, ext, True

        placeholder = f"KURAL_VOICE_LIPSYNC:{job_id}:{lipsync_provider}:offline".encode()
        return placeholder, "mp4", False
