"""Speech to timed text: Sarvam (one pass, code-mixed) or Gemini (YouTube link or audio)."""

from __future__ import annotations

import base64
import json
import math
import re
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from lucid_core import http
from lucid_core.captions import Word, paragraphs
from lucid_core.errors import LucidError
from lucid_core.llm import GEMINI_URL, Model, bad_answer, gemini_generate, gemini_text, parse_reply
from lucid_core.media import speech_audio
from lucid_core.money import (
    GEMINI_AUDIO_TOKENS_PER_SEC,
    GEMINI_FRAME_TOKENS,
    sarvam_cost,
    token_cost,
)

SARVAM = "https://api.sarvam.ai/speech-to-text"
SARVAM_BATCH = SARVAM + "/job/v1"
SARVAM_MODEL = "saaras:v4"
SARVAM_REST_MAX_SEC = 30
SARVAM_BATCH_MAX_SEC = 2 * 3600
SARVAM_POLL_SEC = 5
SARVAM_GIVE_UP_SEC = 3600
GEMINI_WINDOW_SEC = 1200
GEMINI_VIDEO_FPS = 0.2
# The most a window's answer may hold. Measured 2026-12-29 over 5 minutes each: 10.2 tokens a second
# for a Tamil talk in Tamil script (G320aawWnH4), 7.4 for English with Tamil verses (R3No-fFeiKs).
GEMINI_ANSWER_TOKENS_PER_SEC, GEMINI_ANSWER_EXTRA = 15, 1000
GEMINI_PROMPT_TOKENS = 500

GEMINI_SCHEMA = {
    "type": "object",
    "properties": {
        "language": {"type": "string"},
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"start": {"type": "string"}, "text": {"type": "string"}},
                "required": ["start", "text"],
            },
        },
    },
    "required": ["language", "segments"],
}
GEMINI_PROMPT = (
    "Transcribe the speech verbatim, keeping every language as spoken. Write Tamil in Tamil script, "
    "Hindi and Sanskrit in Devanagari, and English in Latin letters. Split it into segments of one or "
    "two sentences. Give each segment's start time as MM:SS counted from the beginning of the whole {source}. "
    "`language` is the main language's two-letter code. If nobody speaks, return no segments."
)


class Progress(Protocol):
    """What a running job offers the transcriber (see pipeline.JobContext)."""

    provider_job_id: str | None
    provider_state: dict[str, Any]

    def progress(self, percent: int, label: str) -> None: ...
    def charge(self, micro: int) -> None: ...
    def checkpoint(self, provider_job_id: str | None, state: dict[str, Any]) -> None: ...


@dataclass
class Result:
    engine: str
    language: str | None
    paragraphs: list[Word]
    words: list[Word] | None = None  # only when each has a time of its own
    approx: bool = False


def no_speech() -> LucidError:
    return LucidError(422, "no_speech", "Lucid couldn't hear any speech in this video.")


# Sarvam -----------------------------------------------------------------------------------------


def sarvam_result(data: dict[str, Any], duration: float) -> Result:
    language = data.get("language_code")
    words = [
        {"text": w["text"], "start": w["start"], "end": w["end"]}
        for w in data.get("words") or []
        if w.get("start") is not None and w.get("end") is not None and w.get("text", "").strip()
    ]
    if words:
        return Result("sarvam", language, paragraphs(words), words)
    text = (data.get("transcript") or "").split()
    if not text:
        raise no_speech()
    # No word times: spread the words evenly and say the times are approximate.
    step = duration / len(text)
    spread = [{"text": t, "start": i * step, "end": (i + 1) * step} for i, t in enumerate(text)]
    return Result("sarvam", language, paragraphs(spread), None, approx=True)


def _sarvam_options(terms: list[str]) -> dict[str, Any]:
    return {
        "model": SARVAM_MODEL,
        "mode": "codemix",
        "language_code": "unknown",
        "timestamp_granularity": "word",
        "keyterms": terms,
    }


def sarvam_resume(key: str, job: Progress) -> Result:
    """Collect a Batch job that was already paid for. The sound itself isn't needed again."""
    return _sarvam_batch(key, None, job.provider_state["duration"], [], job)


def sarvam(key: str, audio: Path, duration: float, terms: list[str], job: Progress) -> Result:
    if duration <= SARVAM_REST_MAX_SEC:
        options = _sarvam_options(terms)
        options["keyterms"] = json.dumps(terms, ensure_ascii=False)
        reply = http.request(
            "sarvam",
            "POST",
            SARVAM,
            headers={"api-subscription-key": key},
            data=options,
            files={"file": (audio.name, audio.read_bytes(), "audio/mpeg")},
            timeout=60,
        )
        job.charge(sarvam_cost(duration))
        return sarvam_result(reply.json(), duration)
    if duration > SARVAM_BATCH_MAX_SEC:
        raise LucidError(
            422, "too_long", "Sarvam reads up to 2 hours at a time. Pick Gemini for this one."
        )
    return _sarvam_batch(key, audio, duration, terms, job)


def _sarvam_batch(
    key: str, audio: Path | None, duration: float, terms: list[str], job: Progress
) -> Result:
    """Create, upload, start, poll, download.

    The provider's job id is saved as soon as it exists and the charge as soon as it starts, so a
    worker that restarts goes back to polling the same paid job and never submits a second one.
    """
    headers = {"api-subscription-key": key}

    def call(method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return http.request(
            "sarvam", method, SARVAM_BATCH + path, headers=headers, json=body, timeout=60
        ).json()

    job_id = job.provider_job_id
    if not job_id:
        options = _sarvam_options(terms) | {"with_diarization": False}
        job_id = call("POST", "", {"job_parameters": options})["job_id"]
        job.checkpoint(job_id, {})
    if audio and not job.provider_state.get("started"):
        links = call("POST", "/upload-files", {"job_id": job_id, "files": [audio.name]})
        # The upload link is already signed: the API key must not go to the storage host.
        http.request(
            "sarvam",
            "PUT",
            links["upload_urls"][audio.name]["file_url"],
            content=audio.read_bytes(),
            headers={"x-ms-blob-type": "BlockBlob", "Content-Type": "audio/mpeg"},
            timeout=600,
        )
        # Recorded before starting, so a crash in between can't lead to a second charge. The loop
        # below starts a job that Sarvam still reports as only "Accepted".
        job.checkpoint(job_id, {"started": True, "duration": duration})
        job.charge(sarvam_cost(duration))

    asked_to_start = False
    deadline = time.monotonic() + SARVAM_GIVE_UP_SEC
    while True:
        try:
            status = call("GET", f"/{job_id}/status")
        except LucidError as error:
            if error.code == "provider_failed" and "(error 404)" in error.message:
                job.checkpoint(None, {})
            raise
        state = status.get("job_state", "")
        if state in ("Completed", "PartiallyCompleted"):
            break
        if state == "Failed":
            job.checkpoint(None, {})  # a retry must create a new job
            raise LucidError(502, "provider_failed", "Sarvam couldn't transcribe this one.")
        if state == "Accepted" and not asked_to_start:
            call("POST", f"/{job_id}/start", {})
            asked_to_start = True
        if time.monotonic() > deadline:
            raise LucidError(
                504, "provider_timeout", "Sarvam is taking too long. Retry to keep waiting."
            )
        job.progress(45, "Listening to the talk")
        time.sleep(SARVAM_POLL_SEC)

    outputs = (status.get("job_details") or [{}])[0].get("outputs") or []
    if not outputs:
        job.checkpoint(None, {})
        raise LucidError(502, "provider_failed", "Sarvam couldn't transcribe this one.")
    name = outputs[0]["file_name"]
    links = call("POST", "/download-files", {"job_id": job_id, "files": [name]})
    data = http.request(
        "sarvam", "GET", links["download_urls"][name]["file_url"], timeout=120
    ).json()
    return sarvam_result(data, duration)


# Gemini -----------------------------------------------------------------------------------------


def clock_seconds(stamp: str) -> float | None:
    """ "20:04", "1:02:03" or "75" to seconds."""
    if not re.fullmatch(r"\d+(:\d{1,2}){0,2}(\.\d+)?", stamp.strip()):
        return None
    total = 0.0
    for part in stamp.strip().split(":"):
        total = total * 60 + float(part)
    return total


def window_segments(
    raw: list[dict[str, str]], start: float, end: float, relative: bool = False
) -> list[Word]:
    """Gemini's segments for one window, with bad or out-of-order times removed."""
    timed = [(clock_seconds(s.get("start", "")), " ".join(s.get("text", "").split())) for s in raw]
    kept = [(t, text) for t, text in timed if t is not None and text]
    # Audio clips always count from 0. YouTube links are asked for full-video times, though Gemini
    # may count from the window start instead.
    if (
        start
        and kept
        and (relative or (max(t for t, _ in kept) <= end - start and kept[0][0] < start))
    ):
        kept = [(t + start, text) for t, text in kept]
    result: list[Word] = []
    for t, text in kept:
        t = min(max(t, result[-1]["start"] if result else start), end)
        if result:
            result[-1]["end"] = t
        result.append({"text": text, "start": t, "end": end})
    return result


def _windows(duration: float) -> list[tuple[float, float]]:
    count = max(1, round(duration / GEMINI_WINDOW_SEC))
    size = duration / count
    return [
        (int(i * size), int((i + 1) * size) if i + 1 < count else duration) for i in range(count)
    ]


def _answer_tokens(seconds: float) -> int:
    return GEMINI_ANSWER_EXTRA + math.ceil(seconds * GEMINI_ANSWER_TOKENS_PER_SEC)


def gemini_cost(model: Model, duration: float, fps: float = 0) -> int:
    """The most a transcription can cost: each window is held to the answer length counted here."""
    per_second = GEMINI_AUDIO_TOKENS_PER_SEC + GEMINI_FRAME_TOKENS * fps
    return sum(
        token_cost(
            model.price,
            math.ceil((end - start) * per_second) + GEMINI_PROMPT_TOKENS,
            _answer_tokens(end - start),
        )
        for start, end in _windows(duration)
    )


def _gemini(
    engine: str,
    key: str,
    model: Model,
    duration: float,
    source: str,
    job: Progress,
    parts: Callable[[float, float], list[dict[str, Any]]],
    relative: bool = False,
) -> Result:
    """Read each window, keeping finished ones in the job so a retry doesn't pay for them again."""
    windows = _windows(duration)
    done: dict[str, Any] = dict(job.provider_state.get("windows", {}))
    prompt = {"text": GEMINI_PROMPT.format(source=source)}

    def read(index: int) -> tuple[dict[str, Any] | None, int, LucidError | None]:
        start, end = windows[index]
        reply = gemini_generate(
            key,
            model.name,
            [*parts(start, end), prompt],
            GEMINI_SCHEMA,
            _answer_tokens(end - start),
            mediaResolution="MEDIA_RESOLUTION_LOW",
        )
        answer = gemini_text(reply, model)
        cost = token_cost(model.price, answer.tokens_in, answer.tokens_out)
        try:
            data = parse_reply(answer, model)
        except LucidError as error:
            return None, cost, error
        if not isinstance(data.get("segments"), list):
            return None, cost, bad_answer(model)
        return data, cost, None

    todo = [i for i in range(len(windows)) if str(i) not in done]
    failure: Exception | None = None
    with ThreadPoolExecutor(max_workers=3) as pool:
        waiting: dict[Future[Any], int] = {pool.submit(read, i): i for i in todo}
        # After a failure nothing new is sent, but answers already on their way are paid for: each
        # one is charged and kept, so a retry only asks for what is missing.
        for future in as_completed(waiting):
            if future.cancelled():
                continue
            try:
                data, cost, problem = future.result()
                job.charge(cost)
                if problem:
                    raise problem
                done[str(waiting[future])] = data
                job.checkpoint(None, {"windows": done, "of": len(windows)})
                job.progress(15 + 45 * len(done) // len(windows), "Listening to the talk")
            except Exception as error:
                failure = failure or error
                for other in waiting:
                    other.cancel()
    if failure:
        raise failure

    pieces: list[Word] = []
    for i, (start, end) in enumerate(windows):
        pieces += window_segments(done[str(i)]["segments"], start, end, relative=relative)
    if not pieces:
        raise no_speech()
    return Result(engine, done["0"].get("language"), paragraphs(pieces), approx=True)


def youtube_length(key: str, model: Model, url: str) -> int:
    """Seconds of sound in a public YouTube video, from Gemini's free token counter."""
    body = {
        "model": f"models/{model.name}",
        "contents": [
            {"role": "user", "parts": [{"fileData": {"fileUri": url, "mimeType": "video/mp4"}}]}
        ],
    }
    reply = http.request(
        "gemini",
        "POST",
        GEMINI_URL.format(model=model.name, action="countTokens"),
        headers={"x-goog-api-key": key},
        json={"generateContentRequest": body},
        timeout=60,
    ).json()
    counts = {d["modality"]: d["tokenCount"] for d in reply.get("promptTokensDetails", [])}
    return round(counts.get("AUDIO", 0) / GEMINI_AUDIO_TOKENS_PER_SEC)


def gemini_youtube(key: str, model: Model, url: str, duration: float, job: Progress) -> Result:
    """Gemini opens the public YouTube link itself: nothing is downloaded, so no bot check."""

    def parts(start: float, end: float) -> list[dict[str, Any]]:
        clip = {
            "startOffset": f"{int(start)}s",
            "endOffset": f"{int(end)}s",
            "fps": GEMINI_VIDEO_FPS,
        }
        return [{"fileData": {"fileUri": url, "mimeType": "video/mp4"}, "videoMetadata": clip}]

    return _gemini("gemini-url", key, model, duration, "video", job, parts)


def gemini_audio(
    key: str, model: Model, source: Path, duration: float, folder: Path, job: Progress
) -> Result:
    """Send the sound itself, one window at a time (each well under Gemini's 20 MB limit)."""

    def parts(start: float, end: float) -> list[dict[str, Any]]:
        clip = speech_audio(source, folder / f"window-{int(start)}.mp3", start, end - start)
        data = base64.b64encode(clip.read_bytes()).decode()
        return [{"inlineData": {"mimeType": "audio/mpeg", "data": data}}]

    return _gemini("gemini-audio", key, model, duration, "clip", job, parts, relative=True)
