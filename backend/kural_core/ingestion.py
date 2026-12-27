"""Ingestion utilities: canonical YT/X URL parsing, json3/WebVTT caption parsers, yt-dlp, Supadata."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import html
import json
import re
import shutil
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, urlparse

import httpx
from pydantic import BaseModel

from kural_core.contracts import (
    MediaRef,
    TimestampGranularity,
    TranscriptContract,
    TranscriptSegmentContract,
    WordTiming,
)

YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
    "www.youtu.be",
}
X_HOSTS = {
    "x.com",
    "www.x.com",
    "mobile.x.com",
    "twitter.com",
    "www.twitter.com",
    "mobile.twitter.com",
}

_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_X_STATUS_RE = re.compile(r"^/(?:i/(?:web/)?status|[^/]+/status)/(\d+)(?:/.*)?$")
_VTT_TIME_RE = re.compile(
    r"(?:(?P<h>\d{1,2}):)?(?P<m>\d{2}):(?P<s>\d{2})[.,](?P<ms>\d{3})"
)
_VTT_INLINE_TS_RE = re.compile(r"<(\d{2}:\d{2}:\d{2}\.\d{3})>")
_HTML_TAG_RE = re.compile(r"<[^>]+>")


class ParsedSourceURL(BaseModel):
    """Canonicalized YouTube or X source URL."""

    platform: Literal["youtube", "x"]
    source_id: str
    canonical_url: str
    kind: Literal["watch", "shorts", "live", "embed", "shortlink", "status"]
    handle: str | None = None


def parse_source_url(raw_url: str) -> ParsedSourceURL:
    """Parse and canonicalize YouTube (watch, shorts, live, youtu.be) and X/Twitter URLs."""
    url = raw_url.strip()
    if not url:
        raise ValueError("URL cannot be empty.")
    if "://" not in url:
        url = f"https://{url}"

    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path or ""

    if host in YOUTUBE_HOSTS:
        video_id: str | None = None
        kind: Literal["watch", "shorts", "live", "embed", "shortlink"] = "watch"

        if host in {"youtu.be", "www.youtu.be"}:
            parts = [p for p in path.split("/") if p]
            if parts:
                video_id = parts[0]
                kind = "shortlink"
        else:
            parts = [p for p in path.split("/") if p]
            if path == "/watch" or (parts and parts[0] == "watch"):
                qs = parse_qs(parsed.query)
                video_id = qs.get("v", [None])[0]
                kind = "watch"
            elif len(parts) >= 2 and parts[0] in {"shorts", "live", "embed"}:
                video_id = parts[1]
                kind = parts[0]  # type: ignore[assignment]

        if not video_id or not _YT_ID_RE.match(video_id):
            raise ValueError(f"Invalid YouTube video URL or video ID: {raw_url}")

        return ParsedSourceURL(
            platform="youtube",
            source_id=video_id,
            canonical_url=f"https://www.youtube.com/watch?v={video_id}",
            kind=kind,
        )

    if host in X_HOSTS:
        match = _X_STATUS_RE.match(path)
        if not match:
            raise ValueError(f"Invalid X/Twitter status URL: {raw_url}")
        tweet_id = match.group(1)
        parts = [p for p in path.split("/") if p]
        handle = f"@{parts[0]}" if parts and parts[0] not in {"i", "web"} else None
        canonical = (
            f"https://x.com/{parts[0]}/status/{tweet_id}"
            if handle
            else f"https://x.com/i/status/{tweet_id}"
        )
        return ParsedSourceURL(
            platform="x",
            source_id=tweet_id,
            canonical_url=canonical,
            kind="status",
            handle=handle,
        )

    raise ValueError(f"Unsupported platform host '{host}' in URL: {raw_url}")


def parse_youtube_json3(
    payload: str | dict[str, Any],
) -> tuple[list[TranscriptSegmentContract], TimestampGranularity]:
    """Parse YouTube's ``fmt=json3`` captions while preserving ``tOffsetMs`` word timings."""
    data = json.loads(payload) if isinstance(payload, str) else payload
    events = data.get("events") or []

    segments: list[TranscriptSegmentContract] = []
    any_word_offsets = False
    seq = 0

    for ev in events:
        segs = ev.get("segs")
        if not segs:
            continue

        t_start = int(ev.get("tStartMs", 0))
        d_dur = max(0, int(ev.get("dDurationMs", 0)))
        ev_end = t_start + d_dur

        raw_pieces: list[tuple[str, int | None]] = []
        for s in segs:
            txt = str(s.get("utf8", ""))
            if not txt:
                continue
            offset = s.get("tOffsetMs")
            if offset is not None:
                any_word_offsets = True
                raw_pieces.append((txt, int(offset)))
            else:
                raw_pieces.append((txt, None))

        full_text = re.sub(r"\s+", " ", html.unescape("".join(p[0] for p in raw_pieces))).strip()
        if not full_text:
            continue

        words: list[WordTiming] = []
        if any(p[1] is not None for p in raw_pieces):
            # Build word-level spans using tOffsetMs relative to tStartMs.
            timed_tokens: list[tuple[str, int]] = []
            for txt, offset in raw_pieces:
                cleaned = html.unescape(txt).strip()
                if not cleaned:
                    continue
                token_start = t_start + (offset if offset is not None else 0)
                sub_tokens = cleaned.split()
                for idx, sub in enumerate(sub_tokens):
                    timed_tokens.append((sub, token_start + idx))

            for idx, (word_text, w_start) in enumerate(timed_tokens):
                if idx + 1 < len(timed_tokens):
                    w_end = max(w_start + 1, timed_tokens[idx + 1][1])
                else:
                    w_end = max(w_start + 50, ev_end)
                words.append(WordTiming(w=word_text, s=w_start, e=w_end))

        seg_end = max(ev_end, words[-1].e if words else t_start + 500)
        segments.append(
            TranscriptSegmentContract(
                seq=seq,
                start_ms=t_start,
                end_ms=seg_end,
                text_codemix=full_text,
                words=words or None,
            )
        )
        seq += 1

    granularity: TimestampGranularity = "word" if any_word_offsets else "chunk"
    return segments, granularity


def _parse_vtt_timestamp_ms(ts: str) -> int:
    match = _VTT_TIME_RE.search(ts.strip())
    if not match:
        raise ValueError(f"Invalid WebVTT timestamp: {ts}")
    hours = int(match.group("h") or 0)
    minutes = int(match.group("m"))
    seconds = int(match.group("s"))
    millis = int(match.group("ms"))
    return ((hours * 3600) + (minutes * 60) + seconds) * 1000 + millis


def parse_webvtt(
    vtt_text: str,
) -> tuple[list[TranscriptSegmentContract], TimestampGranularity]:
    """Parse WebVTT captions (including optional inline ``<HH:MM:SS.mmm>`` word timings)."""
    lines = vtt_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    segments: list[TranscriptSegmentContract] = []
    any_word_timings = False
    seq = 0
    i = 0

    while i < len(lines):
        line = lines[i].strip()
        if "-->" not in line:
            i += 1
            continue

        parts = line.split("-->")
        start_ms = _parse_vtt_timestamp_ms(parts[0])
        end_ms = _parse_vtt_timestamp_ms(parts[1].split()[0])
        if end_ms < start_ms:
            end_ms = start_ms

        i += 1
        cue_lines: list[str] = []
        while i < len(lines) and lines[i].strip() != "":
            cue_lines.append(lines[i])
            i += 1

        raw_cue = " ".join(cue_lines).strip()
        if not raw_cue:
            continue

        # Check for inline WebVTT word timestamps like `word<00:00:01.200><c> next</c>`
        words: list[WordTiming] | None = None
        if _VTT_INLINE_TS_RE.search(raw_cue):
            any_word_timings = True
            tokens = _VTT_INLINE_TS_RE.split(raw_cue)
            # tokens alternates: [text0, ts1, text1, ts2, text2, ...]
            timed_chunks: list[tuple[int, str]] = []
            current_ms = start_ms
            for idx, part in enumerate(tokens):
                if idx % 2 == 1:
                    current_ms = _parse_vtt_timestamp_ms(part)
                else:
                    clean_chunk = re.sub(r"\s+", " ", html.unescape(_HTML_TAG_RE.sub("", part))).strip()
                    if clean_chunk:
                        timed_chunks.append((current_ms, clean_chunk))

            built_words: list[WordTiming] = []
            for idx, (c_start, c_text) in enumerate(timed_chunks):
                c_end = timed_chunks[idx + 1][0] if idx + 1 < len(timed_chunks) else end_ms
                c_end = max(c_start + 1, c_end)
                sub_words = c_text.split()
                step = max(1, (c_end - c_start) // max(1, len(sub_words)))
                for w_idx, w_str in enumerate(sub_words):
                    ws = c_start + w_idx * step
                    we = c_end if w_idx == len(sub_words) - 1 else min(c_end, ws + step)
                    built_words.append(WordTiming(w=w_str, s=ws, e=max(ws + 1, we)))
            if built_words:
                words = built_words

        clean_text = re.sub(r"\s+", " ", html.unescape(_HTML_TAG_RE.sub("", raw_cue))).strip()
        if not clean_text:
            continue

        segments.append(
            TranscriptSegmentContract(
                seq=seq,
                start_ms=start_ms,
                end_ms=end_ms,
                text_codemix=clean_text,
                words=words,
            )
        )
        seq += 1

    granularity: TimestampGranularity = "word" if any_word_timings else "chunk"
    return segments, granularity


class YtDlpWrapper:
    """Async local ``yt-dlp`` wrapper using ``create_subprocess_exec`` (never shell)."""

    def __init__(self, binary: str = "yt-dlp", cookies_file: str | None = None) -> None:
        self.binary = binary
        self.cookies_file = (cookies_file or "").strip() or None

    def is_available(self) -> bool:
        return shutil.which(self.binary) is not None

    async def _run(self, args: list[str], timeout_sec: float = 120.0) -> tuple[int, str, str]:
        if not self.is_available():
            raise RuntimeError(f"'{self.binary}' is not installed or not on PATH.")
        cmd_args = list(args)
        if self.cookies_file and Path(self.cookies_file).is_file():
            cmd_args = ["--cookies", self.cookies_file, *cmd_args]
        proc = await asyncio.create_subprocess_exec(
            self.binary,
            *cmd_args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
        except TimeoutError as exc:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
            raise RuntimeError(f"yt-dlp timed out after {timeout_sec}s") from exc
        except asyncio.CancelledError:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
            raise
        return proc.returncode or 0, stdout_b.decode("utf-8", errors="replace"), stderr_b.decode(
            "utf-8", errors="replace"
        )

    async def fetch_metadata(self, url: str) -> dict[str, Any]:
        rc, stdout, stderr = await self._run(["--dump-single-json", "--no-warnings", "--skip-download", url])
        if rc != 0:
            raise RuntimeError(f"yt-dlp metadata failed ({rc}): {stderr.strip()}")
        return json.loads(stdout)

    async def probe_duration_sec(self, media_path: Path) -> int:
        """Probe integer media duration in seconds using ``ffprobe`` (0 if unavailable)."""
        ffprobe = shutil.which("ffprobe")
        if not ffprobe or not media_path.exists():
            return 0
        proc = await asyncio.create_subprocess_exec(
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, _ = await asyncio.wait_for(proc.communicate(), timeout=20.0)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
            return 0
        except asyncio.CancelledError:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
            raise
        if proc.returncode != 0:
            return 0
        raw = stdout_b.decode("utf-8", errors="replace").strip()
        try:
            return max(0, int(round(float(raw))))
        except ValueError:
            return 0

    async def download_audio(self, url: str, video_id: str, out_dir: Path) -> MediaRef:
        out_dir.mkdir(parents=True, exist_ok=True)
        out_template = str(out_dir / f"{video_id}.%(ext)s")
        rc, _stdout, stderr = await self._run(
            [
                "-f",
                "bestaudio[ext=m4a]/bestaudio",
                "--no-playlist",
                "--no-warnings",
                "-o",
                out_template,
                url,
            ],
            timeout_sec=300.0,
        )
        if rc != 0:
            err_text = stderr.strip()
            if "Sign in to confirm" in err_text or "not a bot" in err_text:
                raise RuntimeError(
                    "YouTube blocked this cloud server IP (bot check). Upload the audio/video file "
                    "directly in Studio or pair your Mac M4 Pro daemon in Settings."
                )
            raise RuntimeError(f"yt-dlp audio download failed ({rc}): {err_text}")

        matches = sorted(
            p for p in out_dir.glob(f"{video_id}.*") if p.suffix.lower() not in {".part", ".ytdl"}
        )
        if not matches:
            raise RuntimeError("yt-dlp completed but no output audio file was created.")
        audio_path = matches[0].resolve()
        raw_bytes = audio_path.read_bytes()
        duration_sec = await self.probe_duration_sec(audio_path)
        return MediaRef(
            video_id=video_id,
            local_path=str(audio_path),
            remote_url=url,
            mime_type="audio/mp4" if audio_path.suffix.lower() == ".m4a" else "audio/webm",
            duration_sec=duration_sec,
            byte_size=len(raw_bytes),
            sha256=hashlib.sha256(raw_bytes).hexdigest(),
            cache_host="daemon",
        )

    async def download_video(self, url: str, video_id: str, out_dir: Path) -> MediaRef:
        """Download up to 1080p MP4 video for local paced MP4 rendering."""
        out_dir.mkdir(parents=True, exist_ok=True)
        out_template = str(out_dir / f"{video_id}_video.%(ext)s")
        rc, _stdout, stderr = await self._run(
            [
                "-f",
                "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best[height<=1080]",
                "--merge-output-format",
                "mp4",
                "--no-playlist",
                "--no-warnings",
                "-o",
                out_template,
                url,
            ],
            timeout_sec=600.0,
        )
        if rc != 0:
            err_text = stderr.strip()
            if "Sign in to confirm" in err_text or "not a bot" in err_text:
                raise RuntimeError(
                    "YouTube blocked this cloud server IP (bot check). Upload the audio/video file "
                    "directly in Studio or pair your Mac M4 Pro daemon in Settings."
                )
            raise RuntimeError(f"yt-dlp video download failed ({rc}): {err_text}")

        matches = sorted(
            p
            for p in out_dir.glob(f"{video_id}_video.*")
            if p.suffix.lower() not in {".part", ".ytdl"}
        )
        if not matches:
            raise RuntimeError("yt-dlp completed but no output video file was created.")
        video_path = matches[0].resolve()
        duration_sec = await self.probe_duration_sec(video_path)
        byte_size = video_path.stat().st_size
        hasher = hashlib.sha256()
        with video_path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                hasher.update(chunk)
        return MediaRef(
            video_id=video_id,
            local_path=str(video_path),
            remote_url=url,
            mime_type="video/mp4",
            duration_sec=duration_sec,
            byte_size=byte_size,
            sha256=hasher.hexdigest(),
            cache_host="daemon",
        )

    async def fetch_subtitles(self, url: str, video_id: str, out_dir: Path) -> tuple[str, str] | None:
        """Download best available json3 or vtt subtitles; returns ``(format, content)`` or None."""
        out_dir.mkdir(parents=True, exist_ok=True)
        out_template = str(out_dir / f"{video_id}_sub.%(ext)s")
        rc, _stdout, _stderr = await self._run(
            [
                "--skip-download",
                "--write-subs",
                "--write-auto-subs",
                "--sub-format",
                "json3/vtt",
                "--sub-langs",
                "en.*,ta.*,hi.*,sa.*",
                "--no-warnings",
                "-o",
                out_template,
                url,
            ]
        )
        if rc != 0:
            return None
        for ext in ("json3", "vtt"):
            found = sorted(out_dir.glob(f"{video_id}_sub*.{ext}"))
            if found:
                return ext, found[0].read_text(encoding="utf-8", errors="replace")
        return None

    async def expand_playlist(self, url: str, max_items: int = 25) -> list[str]:
        """Expand a YouTube playlist or channel URL into up to ``max_items`` canonical video URLs."""
        safe_limit = max(1, min(200, int(max_items)))
        rc, stdout, stderr = await self._run(
            [
                "--flat-playlist",
                "--dump-json",
                "--playlist-end",
                str(safe_limit),
                "--no-warnings",
                url,
            ],
            timeout_sec=60.0,
        )
        if rc != 0:
            raise RuntimeError(f"yt-dlp playlist expansion failed ({rc}): {stderr.strip()}")

        seen: set[str] = set()
        urls: list[str] = []
        for raw_line in stdout.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(entry, dict):
                continue
            candidate = entry.get("webpage_url") or entry.get("url")
            entry_id = entry.get("id")
            if isinstance(candidate, str) and candidate.startswith(("http://", "https://")):
                video_url = candidate
            elif isinstance(entry_id, str) and _YT_ID_RE.match(entry_id):
                video_url = f"https://www.youtube.com/watch?v={entry_id}"
            elif isinstance(candidate, str) and _YT_ID_RE.match(candidate):
                video_url = f"https://www.youtube.com/watch?v={candidate}"
            else:
                continue
            if video_url in seen:
                continue
            seen.add(video_url)
            urls.append(video_url)
            if len(urls) >= safe_limit:
                break
        return urls


class SupadataClient:
    """Async HTTP client for Tier-3 Supadata transcript fallback (YouTube & X)."""

    BASE_URL = "https://api.supadata.ai/v1"

    def __init__(
        self,
        api_key: str,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_sec: float = 45.0,
    ) -> None:
        self.api_key = api_key
        self._external_client = client
        self.timeout_sec = timeout_sec

    async def fetch_transcript(
        self,
        source_url: str,
        *,
        video_id: str,
        lang: str | None = None,
        mode: Literal["auto", "native", "generate"] = "auto",
    ) -> tuple[TranscriptContract, int]:
        """Fetch transcript via Supadata and return ``(TranscriptContract, credits_used)``."""
        if not self.api_key:
            raise RuntimeError("SUPADATA_API_KEY is not configured.")

        params: dict[str, str] = {"url": source_url, "mode": mode}
        if lang:
            params["lang"] = lang

        headers = {"x-api-key": self.api_key, "Accept": "application/json"}
        if self._external_client is not None:
            resp = await self._external_client.get(
                f"{self.BASE_URL}/transcript", params=params, headers=headers, timeout=self.timeout_sec
            )
        else:
            async with httpx.AsyncClient(timeout=self.timeout_sec) as client:
                resp = await client.get(f"{self.BASE_URL}/transcript", params=params, headers=headers)

        resp.raise_for_status()
        payload = resp.json()

        content = payload.get("content") or []
        segments: list[TranscriptSegmentContract] = []
        if isinstance(content, list):
            for idx, item in enumerate(content):
                text_val = str(item.get("text", "")).strip()
                if not text_val:
                    continue
                offset_ms = int(item.get("offset", 0))
                dur_ms = int(item.get("duration", 1000))
                segments.append(
                    TranscriptSegmentContract(
                        seq=idx,
                        start_ms=offset_ms,
                        end_ms=offset_ms + max(0, dur_ms),
                        text_codemix=text_val,
                    )
                )
        elif isinstance(content, str) and content.strip():
            segments.append(
                TranscriptSegmentContract(
                    seq=0,
                    start_ms=0,
                    end_ms=1000,
                    text_codemix=content.strip(),
                )
            )

        credits_used = int(payload.get("creditsUsed", 1))
        transcript = TranscriptContract(
            id=f"supadata_{video_id}",
            video_id=video_id,
            provider="supadata",
            mode="codemix",
            language_code=payload.get("lang"),
            timestamp_granularity="chunk",
            diarized=False,
            segments=segments,
        )
        return transcript, credits_used
