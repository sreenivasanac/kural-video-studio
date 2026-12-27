"""Live HTTP provider adapters & audio slicing for decoupled ``kural_voice``.

HARD BOUNDARY: imports ONLY stdlib, third-party, and ``kural_core.contracts``.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import shutil
from pathlib import Path
from typing import Any

import httpx

from kural_core.contracts import MediaRef

SARVAM_TTS_MAX_CHARS = 2500
DEFAULT_ELEVENLABS_VOICE_ID = "21m00Tcm4TlvDq8ikWAM"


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
    """ElevenLabs Voice Changer v2 (speech-to-speech) HTTP adapter."""

    BASE_URL = "https://api.elevenlabs.io/v1/voice-changer"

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
        accent_val = max(0, min(100, int(params.get("accent_strength", 65)))) / 100.0
        melody_val = max(0, min(100, int(params.get("melody_preservation", 80)))) / 100.0
        cadence_val = max(0, min(100, int(params.get("cadence_preservation", 85)))) / 100.0
        voice_settings = {
            "stability": round(cadence_val, 2),
            "similarity_boost": round(melody_val, 2),
            "style": round(accent_val, 2),
            "use_speaker_boost": True,
        }
        url = f"{self.BASE_URL}/{voice_id}?output_format=mp3_44100_128"
        headers = {"xi-api-key": self.api_key}
        form_data = {
            "model_id": "eleven_multilingual_sts_v2",
            "voice_settings": json.dumps(voice_settings),
            "remove_background_noise": str(bool(params.get("remove_background_noise", False))).lower(),
        }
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
    """Sarvam Bulbul v3 Indic TTS/dubbing HTTP adapter."""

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

    async def synthesize(
        self,
        text: str,
        *,
        language_code: str = "hi-IN",
        params: dict[str, Any] | None = None,
    ) -> tuple[bytes, str]:
        opts = params or {}
        payload = {
            "text": text.strip()[:SARVAM_TTS_MAX_CHARS],
            "language_code": language_code or "hi-IN",
            "model": str(opts.get("model") or "bulbul:v3"),
            "speaker": str(opts.get("speaker") or "shubh"),
            "pace": float(opts.get("pace", 1.0)),
        }
        headers = {"api-subscription-key": self.api_key}
        if self._client is not None:
            resp = await self._client.post(
                self.TTS_URL, headers=headers, json=payload, timeout=self.timeout_sec
            )
        else:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.post(self.TTS_URL, headers=headers, json=payload)
        resp.raise_for_status()
        audios = resp.json().get("audios") or []
        if not audios:
            raise RuntimeError("Sarvam TTS response missing 'audios' array.")
        return base64.b64decode(audios[0]), "wav"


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
    """Fish Audio S2.1 Pro voice-cloning TTS adapter."""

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

    async def synthesize(
        self,
        text: str,
        params: dict[str, Any] | None = None,
    ) -> tuple[bytes, str]:
        opts = params or {}
        payload: dict[str, Any] = {
            "text": text.strip()[:4000],
            "model": "s2.1-pro",
            "format": "mp3",
        }
        if opts.get("reference_id"):
            payload["reference_id"] = str(opts["reference_id"])
        headers = {"Authorization": f"Bearer {self.api_key}"}
        if self._client is not None:
            resp = await self._client.post(
                self.API_URL, headers=headers, json=payload, timeout=self.timeout_sec
            )
        else:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.post(self.API_URL, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.content, "mp3"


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
    """Turnkey commercial HeyGen video translate/lip-sync adapter."""

    API_URL = "https://api.heygen.com/v2/video_translate"

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_sec: float = 300.0,
    ) -> None:
        self.api_key = api_key
        self._client = client
        self.timeout_sec = timeout_sec

    async def render(
        self,
        *,
        video_url: str | None,
        target_language: str = "English",
        precision: bool = False,
    ) -> tuple[bytes, str]:
        headers = {"X-Api-Key": self.api_key}
        payload = {
            "video_url": video_url or "",
            "output_language": target_language,
            "mode": "quality" if precision else "speed",
        }
        if self._client is not None:
            resp = await self._client.post(
                self.API_URL, headers=headers, json=payload, timeout=self.timeout_sec
            )
        else:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.post(self.API_URL, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.content, "mp4"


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
    ) -> tuple[bytes, str, bool]:
        """Return ``(content_bytes, file_ext, used_live_api)``."""
        if audio_provider == "elevenlabs_vc_v2" and self._keys.get("elevenlabs") and audio_bytes:
            client = ElevenLabsVoiceChangerClient(
                self._keys["elevenlabs"], client=self._client
            )
            content, ext = await client.convert(audio_bytes, filename, params)
            return content, ext, True

        if audio_provider == "sarvam_dub" and self._keys.get("sarvam") and transcript_text.strip():
            client = SarvamDubClient(self._keys["sarvam"], client=self._client)
            content, ext = await client.synthesize(
                transcript_text, language_code=language_code or "hi-IN", params=params
            )
            return content, ext, True

        if audio_provider == "krisp_ac" and self._keys.get("krisp") and audio_bytes:
            client = KrispAccentClient(self._keys["krisp"], client=self._client)
            content, ext = await client.convert(audio_bytes, filename)
            return content, ext, True

        if audio_provider == "fish_s2_pro" and self._keys.get("fish") and transcript_text.strip():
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

        if lipsync_provider == "heygen" and self._keys.get("heygen") and video_url:
            client = HeyGenVideoClient(self._keys["heygen"], client=self._client)
            content, ext = await client.render(
                video_url=video_url,
                target_language=str(params.get("target_language") or "English"),
                precision=bool(params.get("heygen_precision", False)),
            )
            return content, ext, True

        placeholder = f"KURAL_VOICE_LIPSYNC:{job_id}:{lipsync_provider}:offline".encode()
        return placeholder, "mp4", False
