"""ToS-safety guard tests and single-pass / map-reduce LLM summarization tests."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kural_core.contracts import TranscriptContract, TranscriptSegmentContract
from kural_core.llm import (
    ALLOWED_LLM_PROVIDERS,
    LLMRequest,
    LLMResponse,
    LLMRouter,
    ToSViolationError,
    assert_tos_safe_provider,
    summarize_transcript,
)


def test_allowed_llm_providers_exact_sanctioned_set() -> None:
    expected = {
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
    assert expected == ALLOWED_LLM_PROVIDERS


@pytest.mark.parametrize(
    "forbidden",
    [
        "antigravity",
        "antigravity_oauth",
        "agy",
        "agy_cli",
        "cliproxyapi",
        "claude_cookie_proxy",
        "oauth_spoof",
        "consumer_token_harvest",
    ],
)
def test_tos_guard_rejects_prohibited_providers(forbidden: str) -> None:
    with pytest.raises(ToSViolationError):
        assert_tos_safe_provider(forbidden)

    router = LLMRouter()
    with pytest.raises(ToSViolationError):
        router.get(forbidden)


def test_llm_source_files_contain_zero_prohibited_cli_or_shell_invocations() -> None:
    llm_dir = Path(__file__).resolve().parent.parent / "kural_core" / "llm"
    py_files = sorted(llm_dir.rglob("*.py"))
    assert len(py_files) >= 2

    prohibited_cli_pattern = re.compile(r"\bagy\b", re.IGNORECASE)
    for py_file in py_files:
        src = py_file.read_text(encoding="utf-8")
        assert not prohibited_cli_pattern.search(src), (
            f"Prohibited CLI reference found in {py_file.name}"
        )
        assert "create_subprocess_shell" not in src, f"Shell execution forbidden in {py_file.name}"
        assert "shell=True" not in src, f"shell=True forbidden in {py_file.name}"

    router_src = (llm_dir / "router.py").read_text(encoding="utf-8")
    assert "create_subprocess_exec" in router_src
    assert "--no-session-persistence" in router_src
    assert "--output-format" in router_src


class _FakeSanctionedProvider:
    id = "ollama"
    default_model = "qwen3:8b"
    context_window_tokens = 200

    def __init__(self) -> None:
        self.calls: list[LLMRequest] = []

    def is_available(self) -> bool:
        return True

    async def complete(self, req: LLMRequest) -> LLMResponse:
        self.calls.append(req)
        return LLMResponse(
            provider=self.id,
            model=self.default_model,
            content=f"Summary chunk #{len(self.calls)}",
            input_tokens=50,
            output_tokens=20,
            cost_usd_micros=0,
            latency_ms=10,
        )


@pytest.mark.asyncio
async def test_summarize_single_pass_and_map_reduce() -> None:
    fake = _FakeSanctionedProvider()
    router = LLMRouter({"ollama": fake})

    # Small transcript -> single-pass (1 LLM call)
    short_trn = TranscriptContract(
        id="t1",
        video_id="v1",
        provider="captions",
        segments=[
            TranscriptSegmentContract(seq=0, start_ms=0, end_ms=5000, text_codemix="Advaita Vedanta intro.")
        ],
    )
    resp1 = await summarize_transcript(
        router,
        title="Short Talk",
        duration_sec=5,
        transcript=short_trn,
        system_prompt="Be concise.",
        user_prompt_template="Summarize {{title}}:\n{{transcript}}",
        keyterms=["Advaita"],
        provider_chain=["ollama"],
        context_window_tokens=10_000,
    )
    assert len(fake.calls) == 1
    assert resp1.provider == "ollama"

    # Long transcript exceeding small local context -> map-reduce (>1 LLM calls)
    fake.calls.clear()
    long_segs = [
        TranscriptSegmentContract(
            seq=i,
            start_ms=i * 60_000,
            end_ms=(i + 1) * 60_000,
            text_codemix=f"Segment {i}: " + ("Thiruppavai Pasuram Ramanujacharya " * 15),
        )
        for i in range(25)
    ]
    long_trn = TranscriptContract(id="t2", video_id="v2", provider="sarvam:saaras:v4", segments=long_segs)
    resp2 = await summarize_transcript(
        router,
        title="Long Discourse",
        duration_sec=1500,
        transcript=long_trn,
        system_prompt="Be thorough.",
        user_prompt_template="Synthesize {{title}}:\n{{transcript}}",
        keyterms=["Thiruppavai"],
        provider_chain=["ollama"],
        context_window_tokens=200,
    )
    assert len(fake.calls) >= 3  # at least 2 map chunks + 1 reduce pass
    assert resp2.metadata.get("strategy") == "map_reduce"
