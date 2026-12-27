"""Strictly ToS-safe LLM router with single-pass & map-reduce summarization helpers."""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

import httpx
from jinja2 import Template

from kural_core.contracts import TranscriptContract, TranscriptSegmentContract
from kural_core.llm.policy import ALLOWED_LLM_PROVIDERS, assert_tos_safe_provider


@dataclass(slots=True)
class LLMRequest:
    system_prompt: str
    user_prompt: str
    model: str | None = None
    max_tokens: int = 2048
    temperature: float = 0.2


@dataclass(slots=True)
class LLMResponse:
    provider: str
    model: str
    content: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd_micros: int = 0
    latency_ms: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


class PartialLLMUsageError(RuntimeError):
    """Raised when a multi-step map-reduce call fails after incurring paid usage."""

    def __init__(
        self,
        message: str,
        *,
        input_tokens: int,
        output_tokens: int,
        cost_usd_micros: int,
        completed_calls: int,
        partial_notes: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cost_usd_micros = cost_usd_micros
        self.completed_calls = completed_calls
        self.partial_notes = list(partial_notes or [])


@runtime_checkable
class LLMProvider(Protocol):
    id: str
    default_model: str
    context_window_tokens: int

    def is_available(self) -> bool:
        ...

    async def complete(self, req: LLMRequest) -> LLMResponse:
        ...


class OpenAIBYOKAdapter:
    id = "openai_byok"
    default_model = "gpt-5-mini"
    context_window_tokens = 128_000

    def __init__(self, api_key: str, *, client: httpx.AsyncClient | None = None) -> None:
        self.api_key = api_key
        self._client = client

    def is_available(self) -> bool:
        return bool(self.api_key)

    async def complete(self, req: LLMRequest) -> LLMResponse:
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured.")
        t0 = time.monotonic()
        model = req.model or self.default_model
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": req.system_prompt},
                {"role": "user", "content": req.user_prompt},
            ],
            "temperature": req.temperature,
            "max_tokens": req.max_tokens,
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}
        if self._client is not None:
            resp = await self._client.post(
                "https://api.openai.com/v1/chat/completions", headers=headers, json=payload, timeout=90.0
            )
        else:
            async with httpx.AsyncClient(timeout=90.0) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions", headers=headers, json=payload
                )
        resp.raise_for_status()
        data = resp.json()
        usage = data.get("usage") or {}
        in_tok = int(usage.get("prompt_tokens", 0))
        out_tok = int(usage.get("completion_tokens", 0))
        content = data["choices"][0]["message"]["content"]
        return LLMResponse(
            provider=self.id,
            model=model,
            content=content,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd_micros=int(in_tok * 0.25 + out_tok * 1.5),
            latency_ms=int((time.monotonic() - t0) * 1000),
        )


class OpenAISIWCAdapter:
    """Official OpenAI Sign in with ChatGPT (PKCE OAuth plan-usage) adapter."""

    id = "openai_siwc"
    default_model = "gpt-5-mini"
    context_window_tokens = 128_000

    def __init__(self, access_token: str = "", *, client: httpx.AsyncClient | None = None) -> None:
        self.access_token = access_token
        self._client = client

    def is_available(self) -> bool:
        return bool(self.access_token)

    async def complete(self, req: LLMRequest) -> LLMResponse:
        if not self.access_token:
            raise RuntimeError("Sign in with ChatGPT session is not connected.")
        t0 = time.monotonic()
        model = req.model or self.default_model
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": req.system_prompt},
                {"role": "user", "content": req.user_prompt},
            ],
            "temperature": req.temperature,
        }
        headers = {"Authorization": f"Bearer {self.access_token}"}
        if self._client is not None:
            resp = await self._client.post(
                "https://api.openai.com/v1/chat/completions", headers=headers, json=payload, timeout=90.0
            )
        else:
            async with httpx.AsyncClient(timeout=90.0) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/chat/completions", headers=headers, json=payload
                )
        resp.raise_for_status()
        data = resp.json()
        usage = data.get("usage") or {}
        return LLMResponse(
            provider=self.id,
            model=model,
            content=data["choices"][0]["message"]["content"],
            input_tokens=int(usage.get("prompt_tokens", 0)),
            output_tokens=int(usage.get("completion_tokens", 0)),
            cost_usd_micros=0,  # Covered by user's ChatGPT plan usage
            latency_ms=int((time.monotonic() - t0) * 1000),
        )


class AnthropicBYOKAdapter:
    id = "anthropic_byok"
    default_model = "claude-sonnet-4-5"
    context_window_tokens = 200_000

    def __init__(self, api_key: str, *, client: httpx.AsyncClient | None = None) -> None:
        self.api_key = api_key
        self._client = client

    def is_available(self) -> bool:
        return bool(self.api_key)

    async def complete(self, req: LLMRequest) -> LLMResponse:
        if not self.api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not configured.")
        t0 = time.monotonic()
        model = req.model or self.default_model
        payload = {
            "model": model,
            "max_tokens": req.max_tokens,
            "system": req.system_prompt,
            "messages": [{"role": "user", "content": req.user_prompt}],
        }
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}
        if self._client is not None:
            resp = await self._client.post(
                "https://api.anthropic.com/v1/messages", headers=headers, json=payload, timeout=90.0
            )
        else:
            async with httpx.AsyncClient(timeout=90.0) as client:
                resp = await client.post(
                    "https://api.anthropic.com/v1/messages", headers=headers, json=payload
                )
        resp.raise_for_status()
        data = resp.json()
        usage = data.get("usage") or {}
        in_tok = int(usage.get("input_tokens", 0))
        out_tok = int(usage.get("output_tokens", 0))
        content = "".join(
            block.get("text", "") for block in data.get("content", []) if block.get("type") == "text"
        )
        return LLMResponse(
            provider=self.id,
            model=model,
            content=content,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd_micros=int(in_tok * 3 + out_tok * 15),
            latency_ms=int((time.monotonic() - t0) * 1000),
        )


class GeminiBYOKAdapter:
    id = "gemini_byok"
    default_model = "gemini-3.5-flash"
    context_window_tokens = 1_000_000

    def __init__(self, api_key: str, *, client: httpx.AsyncClient | None = None) -> None:
        self.api_key = api_key
        self._client = client

    def is_available(self) -> bool:
        return bool(self.api_key)

    async def complete(self, req: LLMRequest) -> LLMResponse:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        t0 = time.monotonic()
        model = req.model or self.default_model
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": req.system_prompt}]},
            "contents": [{"parts": [{"text": req.user_prompt}]}],
            "generationConfig": {
                "temperature": req.temperature,
                "maxOutputTokens": req.max_tokens,
            },
        }
        headers = {"x-goog-api-key": self.api_key}
        if self._client is not None:
            resp = await self._client.post(url, headers=headers, json=payload, timeout=90.0)
        else:
            async with httpx.AsyncClient(timeout=90.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
        usage = data.get("usageMetadata") or {}
        in_tok = int(usage.get("promptTokenCount", 0))
        out_tok = int(usage.get("candidatesTokenCount", 0))
        content = (
            data.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
        )
        return LLMResponse(
            provider=self.id,
            model=model,
            content=content,
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd_micros=int(in_tok * 0.15 + out_tok * 0.6),
            latency_ms=int((time.monotonic() - t0) * 1000),
        )


class OpenRouterBYOKAdapter:
    id = "openrouter_byok"
    default_model = "google/gemini-2.5-flash"
    context_window_tokens = 128_000

    def __init__(self, api_key: str, *, client: httpx.AsyncClient | None = None) -> None:
        self.api_key = api_key
        self._client = client

    def is_available(self) -> bool:
        return bool(self.api_key)

    async def complete(self, req: LLMRequest) -> LLMResponse:
        if not self.api_key:
            raise RuntimeError("OPENROUTER_API_KEY is not configured.")
        t0 = time.monotonic()
        model = req.model or self.default_model
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": req.system_prompt},
                {"role": "user", "content": req.user_prompt},
            ],
            "temperature": req.temperature,
            "max_tokens": req.max_tokens,
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}
        if self._client is not None:
            resp = await self._client.post(
                "https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload, timeout=90.0
            )
        else:
            async with httpx.AsyncClient(timeout=90.0) as client:
                resp = await client.post(
                    "https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload
                )
        resp.raise_for_status()
        data = resp.json()
        usage = data.get("usage") or {}
        in_tok = int(usage.get("prompt_tokens", 0))
        out_tok = int(usage.get("completion_tokens", 0))
        return LLMResponse(
            provider=self.id,
            model=model,
            content=data["choices"][0]["message"]["content"],
            input_tokens=in_tok,
            output_tokens=out_tok,
            cost_usd_micros=int(in_tok * 0.5 + out_tok * 1.5),
            latency_ms=int((time.monotonic() - t0) * 1000),
        )


class ClaudeCLIAdapter:
    """Unmodified local ``claude -p`` subprocess adapter (M4 Pro daemon only, never reads credentials)."""

    id = "claude_cli"
    default_model = "claude-cli"
    context_window_tokens = 200_000

    def __init__(self, binary: str = "claude") -> None:
        self.binary = binary

    def is_available(self) -> bool:
        return shutil.which(self.binary) is not None

    async def complete(self, req: LLMRequest) -> LLMResponse:
        if not self.is_available():
            raise RuntimeError("Local 'claude' CLI binary is not installed or not on PATH.")
        t0 = time.monotonic()
        combined_prompt = f"{req.system_prompt}\n\n{req.user_prompt}"
        # Unmodified official CLI invocation; no shell, no session persistence, zero credential scraping.
        proc = await asyncio.create_subprocess_exec(
            self.binary,
            "-p",
            combined_prompt,
            "--output-format",
            "stream-json",
            "--no-session-persistence",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=180.0)
        if proc.returncode != 0:
            raise RuntimeError(f"claude CLI exited {proc.returncode}: {stderr_b.decode('utf-8', 'replace')}")

        chunks: list[str] = []
        for line in stdout_b.decode("utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                evt = json.loads(line)
                if isinstance(evt, dict) and evt.get("result"):
                    chunks.append(str(evt["result"]))
                elif isinstance(evt, dict) and evt.get("type") == "assistant":
                    msg = evt.get("message") or {}
                    for part in msg.get("content", []):
                        if isinstance(part, dict) and part.get("type") == "text":
                            chunks.append(str(part.get("text", "")))
            except json.JSONDecodeError:
                chunks.append(line)

        return LLMResponse(
            provider=self.id,
            model=req.model or self.default_model,
            content="\n".join(c for c in chunks if c).strip(),
            cost_usd_micros=0,
            latency_ms=int((time.monotonic() - t0) * 1000),
        )


class OllamaAdapter:
    id = "ollama"
    default_model = "qwen3:8b"
    context_window_tokens = 16_384

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = client

    def is_available(self) -> bool:
        return True

    async def complete(self, req: LLMRequest) -> LLMResponse:
        t0 = time.monotonic()
        model = req.model or self.default_model
        payload = {
            "model": model,
            "stream": False,
            "messages": [
                {"role": "system", "content": req.system_prompt},
                {"role": "user", "content": req.user_prompt},
            ],
        }
        if self._client is not None:
            resp = await self._client.post(f"{self.base_url}/api/chat", json=payload, timeout=120.0)
        else:
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(f"{self.base_url}/api/chat", json=payload)
        resp.raise_for_status()
        data = resp.json()
        return LLMResponse(
            provider=self.id,
            model=model,
            content=data.get("message", {}).get("content", ""),
            input_tokens=int(data.get("prompt_eval_count", 0)),
            output_tokens=int(data.get("eval_count", 0)),
            cost_usd_micros=0,
            latency_ms=int((time.monotonic() - t0) * 1000),
        )


class LMStudioAdapter:
    id = "lmstudio"
    default_model = "local-model"
    context_window_tokens = 16_384

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:1234/v1",
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = client

    def is_available(self) -> bool:
        return True

    async def complete(self, req: LLMRequest) -> LLMResponse:
        t0 = time.monotonic()
        model = req.model or self.default_model
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": req.system_prompt},
                {"role": "user", "content": req.user_prompt},
            ],
            "temperature": req.temperature,
        }
        if self._client is not None:
            resp = await self._client.post(f"{self.base_url}/chat/completions", json=payload, timeout=120.0)
        else:
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(f"{self.base_url}/chat/completions", json=payload)
        resp.raise_for_status()
        data = resp.json()
        return LLMResponse(
            provider=self.id,
            model=model,
            content=data["choices"][0]["message"]["content"],
            cost_usd_micros=0,
            latency_ms=int((time.monotonic() - t0) * 1000),
        )


class AppleFMAdapter:
    """Local macOS 26 Foundation Models / MLX companion bridge (127.0.0.1:8743)."""

    id = "apple_fm"
    default_model = "apple-foundation-model"
    context_window_tokens = 8_192

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8743",
        bearer_secret: str = "",
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.bearer_secret = bearer_secret
        self._client = client

    def is_available(self) -> bool:
        return bool(self.bearer_secret)

    async def complete(self, req: LLMRequest) -> LLMResponse:
        if not self.bearer_secret:
            raise RuntimeError("Apple FM local companion bridge is not running.")
        t0 = time.monotonic()
        headers = {"Authorization": f"Bearer {self.bearer_secret}"}
        payload = {
            "system": req.system_prompt,
            "prompt": req.user_prompt,
            "max_tokens": req.max_tokens,
        }
        if self._client is not None:
            resp = await self._client.post(
                f"{self.base_url}/v1/complete", headers=headers, json=payload, timeout=90.0
            )
        else:
            async with httpx.AsyncClient(timeout=90.0) as client:
                resp = await client.post(f"{self.base_url}/v1/complete", headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return LLMResponse(
            provider=self.id,
            model=req.model or self.default_model,
            content=str(data.get("content", "")),
            cost_usd_micros=0,
            latency_ms=int((time.monotonic() - t0) * 1000),
        )


class LLMRouter:
    """Routes LLM calls strictly across sanctioned providers in ``ALLOWED_LLM_PROVIDERS``."""

    def __init__(self, providers: dict[str, LLMProvider] | None = None) -> None:
        self._providers: dict[str, LLMProvider] = {}
        for provider_id, provider in (providers or {}).items():
            self.register(provider_id, provider)

    def register(self, provider_id: str, provider: LLMProvider) -> None:
        safe_id = assert_tos_safe_provider(provider_id)
        self._providers[safe_id] = provider

    def get(self, provider_id: str) -> LLMProvider | None:
        safe_id = assert_tos_safe_provider(provider_id)
        return self._providers.get(safe_id)

    def allowed_providers(self) -> list[str]:
        return sorted(ALLOWED_LLM_PROVIDERS)

    async def complete(
        self,
        req: LLMRequest,
        *,
        provider_chain: list[str],
    ) -> LLMResponse:
        # Validate every provider in the chain upfront so ToS violations fail immediately.
        validated_chain = [assert_tos_safe_provider(pid) for pid in provider_chain]
        errors: list[str] = []
        for pid in validated_chain:
            provider = self._providers.get(pid)
            if provider is None:
                errors.append(f"{pid}: not configured")
                continue
            if not provider.is_available():
                errors.append(f"{pid}: unavailable")
                continue
            try:
                return await provider.complete(req)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{pid}: {exc}")
                continue
        raise RuntimeError("All ToS-safe LLM providers failed: " + "; ".join(errors))


# ---------------------------------------------------------------------------
# Single-Pass & Map-Reduce Summarization Helpers (DESIGN_PLAN §5.4)
# ---------------------------------------------------------------------------


def format_ms_timestamp(ms: int) -> str:
    total_sec = max(0, ms // 1000)
    h, rem = divmod(total_sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def format_segments_for_prompt(segments: list[TranscriptSegmentContract]) -> str:
    lines: list[str] = []
    for seg in segments:
        ts = format_ms_timestamp(seg.start_ms)
        prefix = f"[{ts}] {seg.speaker}: " if seg.speaker else f"[{ts}] "
        lines.append(f"{prefix}{seg.text_codemix}")
    return "\n".join(lines)


def estimate_token_count(text: str) -> int:
    """Rough conservative token estimate (~4 chars/token)."""
    return max(1, len(text) // 4)


def split_segments_into_windows(
    segments: list[TranscriptSegmentContract],
    *,
    window_ms: int = 12 * 60 * 1000,
    overlap_ms: int = 15 * 1000,
) -> list[list[TranscriptSegmentContract]]:
    """Split transcript segments into ~12-minute overlapping windows for map-reduce."""
    if not segments:
        return []
    windows: list[list[TranscriptSegmentContract]] = []
    start_idx = 0
    n = len(segments)
    while start_idx < n:
        win_start = segments[start_idx].start_ms
        win_end = win_start + window_ms
        chunk: list[TranscriptSegmentContract] = []
        idx = start_idx
        while idx < n and (not chunk or segments[idx].start_ms <= win_end):
            chunk.append(segments[idx])
            idx += 1
        windows.append(chunk)
        if idx >= n:
            break
        # Backtrack by overlap_ms so context crosses cleanly between chunks.
        overlap_cutoff = chunk[-1].end_ms - overlap_ms
        next_start = idx
        while next_start > start_idx + 1 and segments[next_start - 1].start_ms >= overlap_cutoff:
            next_start -= 1
        start_idx = next_start
    return windows


async def summarize_transcript(
    router: LLMRouter,
    *,
    title: str,
    duration_sec: int,
    transcript: TranscriptContract,
    system_prompt: str,
    user_prompt_template: str,
    keyterms: list[str],
    provider_chain: list[str],
    context_window_tokens: int | None = None,
) -> LLMResponse:
    """Summarize a transcript using single-pass (large context) or map-reduce (small local context)."""
    validated_chain = [assert_tos_safe_provider(pid) for pid in provider_chain]
    first_avail = next(
        (router.get(pid) for pid in validated_chain if router.get(pid) and router.get(pid).is_available()),  # type: ignore[union-attr]
        None,
    )
    effective_ctx = context_window_tokens or (
        first_avail.context_window_tokens if first_avail is not None else 64_000
    )

    full_transcript_text = format_segments_for_prompt(transcript.segments)
    est_tokens = estimate_token_count(full_transcript_text)
    duration_str = format_ms_timestamp(duration_sec * 1000)
    keyterms_str = ", ".join(keyterms[:50])

    # Single-pass path when context easily accommodates full transcript.
    if est_tokens <= int(effective_ctx * 0.70):
        rendered_user = Template(user_prompt_template).render(
            title=title,
            duration=duration_str,
            keyterms=keyterms_str,
            transcript=full_transcript_text,
        )
        return await router.complete(
            LLMRequest(system_prompt=system_prompt, user_prompt=rendered_user),
            provider_chain=validated_chain,
        )

    # Map-reduce path for smaller local context models.
    windows = split_segments_into_windows(transcript.segments)
    mapped_notes: list[str] = []
    total_in = 0
    total_out = 0
    total_cost = 0
    total_latency = 0

    try:
        for idx, window in enumerate(windows, start=1):
            chunk_text = format_segments_for_prompt(window)
            map_req = LLMRequest(
                system_prompt=system_prompt,
                user_prompt=(
                    f"Part {idx}/{len(windows)} of '{title}'. Keyterms: {keyterms_str}\n"
                    f"Produce concise timestamped study notes preserving exact terms and quotes:\n\n"
                    f"{chunk_text}"
                ),
            )
            part_resp = await router.complete(map_req, provider_chain=validated_chain)
            mapped_notes.append(f"### Part {idx}\n{part_resp.content}")
            total_in += part_resp.input_tokens
            total_out += part_resp.output_tokens
            total_cost += part_resp.cost_usd_micros
            total_latency += part_resp.latency_ms

        reduce_prompt = Template(user_prompt_template).render(
            title=title,
            duration=duration_str,
            keyterms=keyterms_str,
            transcript="\n\n".join(mapped_notes),
        )
        final_resp = await router.complete(
            LLMRequest(system_prompt=system_prompt, user_prompt=reduce_prompt),
            provider_chain=validated_chain,
        )
    except Exception as exc:
        if mapped_notes:
            raise PartialLLMUsageError(
                f"Map-reduce failed after {len(mapped_notes)} completed call(s): {exc}",
                input_tokens=total_in,
                output_tokens=total_out,
                cost_usd_micros=total_cost,
                completed_calls=len(mapped_notes),
                partial_notes=mapped_notes,
            ) from exc
        raise
    final_resp.input_tokens += total_in
    final_resp.output_tokens += total_out
    final_resp.cost_usd_micros += total_cost
    final_resp.latency_ms += total_latency
    final_resp.metadata["strategy"] = "map_reduce"
    final_resp.metadata["chunks"] = len(windows)
    return final_resp


async def answer_transcript_question(
    router: LLMRouter,
    *,
    title: str,
    transcript: TranscriptContract,
    question: str,
    keyterms: list[str],
    provider_chain: list[str],
) -> LLMResponse:
    """Answer a grounded Q&A question citing ``[HH:MM:SS]`` transcript timestamps."""
    transcript_text = format_segments_for_prompt(transcript.segments)
    req = LLMRequest(
        system_prompt=(
            "Answer the user's question strictly from the provided transcript. "
            "Cite exact [HH:MM:SS] timestamps and preserve Indic/Sanskrit/Tamil keyterms."
        ),
        user_prompt=(
            f"Video: {title}\nKeyterms: {', '.join(keyterms[:50])}\n"
            f"Question: {question}\n\nTranscript:\n{transcript_text}"
        ),
    )
    return await router.complete(req, provider_chain=provider_chain)
