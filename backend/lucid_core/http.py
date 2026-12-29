"""One place that makes HTTP clients, so tests can swap the transport and never use the network."""

from __future__ import annotations

from typing import Any

import httpx

from lucid_core.errors import LucidError

transport: httpx.BaseTransport | None = None
# Anthropic's SDK runs on httpx2 and refuses httpx objects, so it has its own.
anthropic_transport: Any = None

NAMES = {
    "gemini": "Gemini",
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "sarvam": "Sarvam",
    "youtube": "YouTube",
    "ollama": "Ollama",
    "lmstudio": "LM Studio",
}


def client(timeout: float = 30) -> httpx.Client:
    return httpx.Client(timeout=timeout, transport=transport)


def provider_error(provider: str, status: int, detail: str = "") -> LucidError:
    """Plain-English error for a failed provider call. Never include keys or signed URLs."""
    name = NAMES.get(provider, provider)
    if "quotaExceeded" in detail:
        status = 429  # YouTube sends 403 for this, which otherwise means a bad key
    if status in (401, 403) or "API_KEY_INVALID" in detail:
        return LucidError(
            424,
            "key_rejected",
            f"{name} rejected the saved key. Check it in Settings.",
            provider=provider,
        )
    if status == 429:
        return LucidError(
            429,
            "quota",
            f"Your {name} quota is used up for now. Try later or pick another model.",
            provider=provider,
        )
    return LucidError(
        502,
        "provider_failed",
        f"{name} couldn't finish the request (error {status}).",
        provider=provider,
    )


def request(
    provider: str, method: str, url: str, *, timeout: float = 30, **kwargs
) -> httpx.Response:  # noqa: ANN003
    try:
        with client(timeout) as http:
            reply = http.request(method, url, **kwargs)
    except httpx.TimeoutException as error:
        raise LucidError(
            504, "provider_timeout", f"{NAMES.get(provider, provider)} took too long to answer."
        ) from error
    except httpx.HTTPError as error:
        raise LucidError(
            502, "provider_failed", f"Couldn't reach {NAMES.get(provider, provider)}."
        ) from error
    if reply.status_code >= 400:
        raise provider_error(provider, reply.status_code, reply.text)
    return reply
