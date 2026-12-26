"""Strict ToS-safety allowlist for LLM providers.

Only vendor-sanctioned BYOK API keys, official OpenAI Sign in with ChatGPT
(PKCE plan usage), unmodified local ``claude -p`` CLI subprocesses, and local
Ollama / LM Studio / Apple Foundation Models bridges are allowed.
OAuth spoofing, consumer token harvesting, and proxy wrapping are prohibited.
"""

from __future__ import annotations

ALLOWED_LLM_PROVIDERS: frozenset[str] = frozenset(
    {
        "openai_byok",
        "anthropic_byok",
        "gemini_byok",
        "openrouter_byok",
        "openai_siwc",
        "claude_cli",
        "ollama",
        "lmstudio",
        "apple_fm",
    }
)

_DISALLOWED_KEYWORDS: tuple[str, ...] = (
    "antigravity",
    "cliproxy",
    "oauth_spoof",
    "token_harvest",
    "cookie_proxy",
    "session_extract",
)


class ToSViolationError(ValueError):
    """Raised whenever a disallowed or unsanctioned LLM provider is requested."""


def assert_tos_safe_provider(provider_id: str) -> str:
    """Validate ``provider_id`` against ``ALLOWED_LLM_PROVIDERS``."""
    normalized = provider_id.strip().lower()
    if any(bad in normalized for bad in _DISALLOWED_KEYWORDS):
        raise ToSViolationError(
            f"Provider '{provider_id}' is explicitly prohibited by Kural's ToS safety policy."
        )
    if normalized not in ALLOWED_LLM_PROVIDERS:
        raise ToSViolationError(
            f"Provider '{provider_id}' is not in ALLOWED_LLM_PROVIDERS: "
            f"{sorted(ALLOWED_LLM_PROVIDERS)}"
        )
    return normalized
