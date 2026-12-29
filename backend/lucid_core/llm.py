"""Model catalogue and one function, `complete_json`, that calls any of them.

`LUCID_DEPLOYMENT_MODE` decides what is offered: a hosted server never runs the `claude` CLI
(its sign-in is for one person's own machine) and never calls a local-model address that is not
on the owner's allowlist.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import anthropic
import httpx

from lucid_core import http
from lucid_core.budget import Meter
from lucid_core.config import get_settings
from lucid_core.db import read_session
from lucid_core.errors import LucidError
from lucid_core.keys import available_providers, require_key
from lucid_core.models import UserSettings
from lucid_core.money import text_tokens, token_cost

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:{action}"
Schema = dict[str, Any]


@dataclass(frozen=True)
class Model:
    provider: str
    name: str
    label: str
    price: tuple[float, float] = (0, 0)  # USD per million tokens (input, output)

    @property
    def id(self) -> str:
        return f"{self.provider}:{self.name}"


# Prices checked 2026-12-28. gemini-3.8-flash is entered at its price from 2027-01-01.
MODELS = [
    Model("gemini", "gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite", (0.30, 2.50)),
    Model("gemini", "gemini-3.8-flash", "Gemini 3.8 Flash", (1.50, 7.50)),
    Model("gemini", "gemini-helium", "Gemini Helium", (1.50, 7.50)),
    Model("anthropic", "claude-haiku-5-5", "Claude Haiku 5.5", (0.10, 0.50)),
    Model("anthropic", "claude-sonnet-5-6", "Claude Sonnet 5.6", (2, 10)),
    Model("anthropic", "claude-opus-5-6", "Claude Opus 5.6", (4, 20)),
    Model("openai", "gpt-6-luna", "GPT-6 Luna", (0.10, 0.50)),
    Model("openai", "gpt-6.1-terra", "GPT-6.1 Terra", (1, 5)),
    Model("openai", "gpt-6.2-sol", "GPT-6.2 Sol", (2, 10)),
]
CLAUDE_CLI = Model("claude-cli", "sonnet", "Claude Code on this computer")
# Claude Haiku 5.5 costs five times more once a prompt passes 100K tokens.
HAIKU_LONG_PROMPT_TOKENS, HAIKU_LONG_PROMPT_FACTOR = 100_000, 5
# Models that answer an error to the "minimal" thinking level the others are asked for.
GEMINI_WITHOUT_MINIMAL = {"gemini-3.8-flash"}

# Accent Dub arrives in Phase 3. These are listed so keys can be added now; nothing calls them.
VOICE_SLOTS = [
    ("fish:s3-pro", "fish", "Fish Audio S3 Pro", True),
    ("sarvam:bulbul:v4-flash", "sarvam", "Sarvam Bulbul v4 Flash", True),
    ("sarvam:bulbul:v3", "sarvam", "Sarvam Bulbul v3", True),
    ("sarvam:dub", "sarvam", "Sarvam Dub", True),
    ("elevenlabs:infinity", "elevenlabs", "ElevenLabs Infinity", False),
    ("gemini:gemini-3.8-flash-tts", "gemini", "Gemini 3.8 Flash TTS", False),
    ("cartesia:sonic-3.6", "cartesia", "Cartesia Sonic 3.6", False),
]


def local_server_url(user_id: str, provider: str) -> str:
    """Address of the user's Ollama or LM Studio, checked against the hosted allowlist."""
    settings = get_settings()
    url = settings.ollama_url if provider == "ollama" else settings.lmstudio_url
    if provider == "ollama":
        with read_session() as session:
            row = session.get(UserSettings, user_id)
        url = (row.ollama_url if row else None) or url
    check_local_url(url)
    return url.rstrip("/")


def check_local_url(url: str) -> None:
    settings = get_settings()
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL:
        parsed = httpx.URL("")
    if parsed.scheme not in ("http", "https") or not parsed.host:
        raise LucidError(422, "bad_url", "Enter a full address, like http://localhost:11434.")
    if settings.hosted and url.rstrip("/") not in settings.allowed_ollama_urls:
        raise LucidError(
            403,
            "blocked_url",
            "This server only calls local-model addresses its owner has approved.",
        )


def _discover_local(user_id: str, provider: str) -> list[dict[str, Any]]:
    name = http.NAMES[provider]
    unavailable = {
        "id": provider,
        "provider": provider,
        "label": name,
        "kind": "local",
        "available": False,
    }
    try:
        url = local_server_url(user_id, provider)
    except LucidError as error:
        return [unavailable | {"reason": error.message}]
    try:
        reply = http.request(provider, "GET", f"{url}/v1/models", timeout=1.5)
        names = [entry["id"] for entry in reply.json()["data"]]
    except (LucidError, ValueError, KeyError, TypeError):
        return [unavailable | {"reason": f"{name} isn't running."}]
    if not names:
        return [unavailable | {"reason": f"{name} is running but has no models."}]
    return [
        unavailable
        | {"id": f"{provider}:{n}", "label": f"{n} ({name})", "available": True, "reason": None}
        for n in names
    ]


def list_models(user_id: str) -> list[dict[str, Any]]:
    """Everything the picker can show: {id, provider, label, kind, available, reason, price}."""
    settings = get_settings()
    keys = available_providers(user_id)

    def entry(id_: str, provider: str, label: str, kind: str, reason: str | None) -> dict[str, Any]:
        return {
            "id": id_,
            "provider": provider,
            "label": label,
            "kind": kind,
            "available": reason is None,
            "reason": reason,
        }

    result = []
    for model in MODELS:
        reason = None if model.provider in keys else f"{http.NAMES[model.provider]} key needed"
        result.append(
            entry(model.id, model.provider, model.label, "api", reason) | {"price": model.price}
        )

    if settings.hosted:
        reason = "Only works when Lucid runs on your own computer"
    else:
        reason = None if shutil.which("claude") else "Claude Code isn't installed on this computer"
    result.append(entry(CLAUDE_CLI.id, CLAUDE_CLI.provider, CLAUDE_CLI.label, "cli", reason))

    with ThreadPoolExecutor() as pool:
        for found in pool.map(lambda p: _discover_local(user_id, p), ("ollama", "lmstudio")):
            result += found

    result.append(
        entry(
            "chatgpt:signin",
            "chatgpt",
            "Sign in with ChatGPT",
            "signin",
            "Waiting for OpenAI to approve this app" if settings.hosted else "Not available yet",
        )
    )
    for id_, provider, label, primary in VOICE_SLOTS:
        slot = entry(id_, provider, label, "voice", "Accent Dub isn't available yet")
        result.append(slot | {"primary": primary, "has_key": provider in keys})
    return result


def find_model(model_id: str) -> Model:
    """Resolve an id, refusing anything this deployment must not run."""
    for model in MODELS:
        if model.id == model_id:
            return model
    provider, _, name = model_id.partition(":")
    if model_id == CLAUDE_CLI.id:
        if get_settings().hosted:
            raise LucidError(403, "model_blocked", "Claude Code only works on your own computer.")
        return CLAUDE_CLI
    if provider in ("ollama", "lmstudio") and name:
        return Model(provider, name, name)
    raise LucidError(422, "unknown_model", "That model isn't available. Pick another one.")


def estimate(model: Model, prompt: str, max_output_tokens: int) -> int:
    tokens = text_tokens(prompt)
    return token_cost(_price(model, tokens), tokens, max_output_tokens)


def _price(model: Model, prompt_tokens: int) -> tuple[float, float]:
    if model.name == "claude-haiku-5-5" and prompt_tokens > HAIKU_LONG_PROMPT_TOKENS:
        return (
            model.price[0] * HAIKU_LONG_PROMPT_FACTOR,
            model.price[1] * HAIKU_LONG_PROMPT_FACTOR,
        )
    return model.price


@dataclass(frozen=True)
class Reply:
    """What a provider sent and will bill for. `problem` is set when the text is no use."""

    text: str
    tokens_in: int = 0
    tokens_out: int = 0
    problem: LucidError | None = None


def complete_json(
    user_id: str,
    model: Model,
    system: str,
    prompt: str,
    schema: Schema,
    max_tokens: int,
    meter: Meter,
) -> tuple[dict[str, Any], int]:
    """Ask for JSON matching `schema`. Returns (data, cost in micro-USD).

    The cost goes on `meter` before the answer is checked: an unusable answer is billed too.
    """
    call = {
        "gemini": _gemini,
        "anthropic": _anthropic,
        "openai": _openai,
        "ollama": _local,
        "lmstudio": _local,
        "claude-cli": _claude_cli,
    }[model.provider]
    reply = call(user_id, model, system, prompt, schema, max_tokens)
    cost = token_cost(_price(model, reply.tokens_in), reply.tokens_in, reply.tokens_out)
    meter.add(cost)
    return parse_reply(reply, model), cost


def parse_reply(reply: Reply, model: Model) -> dict[str, Any]:
    if reply.problem:
        raise reply.problem
    try:
        data = json.loads(reply.text)
    except ValueError as error:
        raise bad_answer(model) from error
    if not isinstance(data, dict):
        raise bad_answer(model)
    return data


def bad_answer(model: Model) -> LucidError:
    return LucidError(
        502, "bad_answer", f"{model.label} sent an answer Lucid couldn't read. Try again."
    )


def _refused(model: Model) -> LucidError:
    return LucidError(502, "refused", f"{model.label} declined this one. Pick another model.")


def _too_long(model: Model) -> LucidError:
    return LucidError(502, "too_long", f"{model.label} ran out of room. Pick another model.")


def gemini_generate(
    key: str,
    model: str,
    parts: list[dict[str, Any]],
    schema: Schema,
    max_tokens: int,
    **config: Any,
) -> dict[str, Any]:
    """Raw Gemini call, shared with the video and audio transcription code."""
    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseJsonSchema": schema,
            "maxOutputTokens": max_tokens,
            "thinkingConfig": {
                "thinkingLevel": "low" if model in GEMINI_WITHOUT_MINIMAL else "minimal"
            },
            **config,
        },
    }
    reply = http.request(
        "gemini",
        "POST",
        GEMINI_URL.format(model=model, action="generateContent"),
        headers={"x-goog-api-key": key},
        json=body,
        timeout=300,
    )
    return reply.json()


def gemini_text(reply: dict[str, Any], model: Model) -> Reply:
    usage = reply.get("usageMetadata", {})
    candidate = (reply.get("candidates") or [{}])[0]
    text = "".join(p.get("text", "") for p in candidate.get("content", {}).get("parts", []))
    problem = None
    if candidate.get("finishReason") == "MAX_TOKENS":
        problem = _too_long(model)
    elif not text:
        problem = _refused(model)
    tokens_out = usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)
    return Reply(text, usage.get("promptTokenCount", 0), tokens_out, problem)


def _gemini(user_id, model, system, prompt, schema, max_tokens):  # noqa: ANN001, ANN202
    parts = [{"text": f"{system}\n\n{prompt}"}]
    key = require_key(user_id, "gemini")
    return gemini_text(gemini_generate(key, model.name, parts, schema, max_tokens), model)


def _anthropic(user_id, model, system, prompt, schema, max_tokens):  # noqa: ANN001, ANN202
    client = anthropic.Anthropic(
        api_key=require_key(user_id, "anthropic"),
        timeout=300,
        http_client=anthropic.DefaultHttpxClient(transport=http.anthropic_transport),
    )
    options: dict[str, Any] = {
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": schema}}
    }
    if model.name == "claude-haiku-5-5":  # the larger models always think, and reject this
        options["thinking"] = {"type": "disabled"}
    try:
        # Streaming, because long answers can outlast a plain request.
        with client.messages.stream(
            model=model.name,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            **options,
        ) as stream:
            reply = stream.get_final_message()
    except anthropic.APIStatusError as error:
        raise http.provider_error("anthropic", error.status_code) from error
    except anthropic.APIConnectionError as error:
        raise LucidError(502, "provider_failed", "Couldn't reach Anthropic.") from error
    problem = None
    if reply.stop_reason != "end_turn":
        kinds = {"refusal": _refused, "max_tokens": _too_long}
        problem = kinds.get(reply.stop_reason or "", bad_answer)(model)
    text = "".join(block.text for block in reply.content if block.type == "text")
    return Reply(text, reply.usage.input_tokens, reply.usage.output_tokens, problem)


def _openai(user_id, model, system, prompt, schema, max_tokens):  # noqa: ANN001, ANN202
    reply = http.request(
        "openai",
        "POST",
        "https://api.openai.com/v1/responses",
        timeout=300,
        headers={"Authorization": f"Bearer {require_key(user_id, 'openai')}"},
        json={
            "model": model.name,
            "instructions": system,
            "input": prompt,
            "max_output_tokens": max_tokens,
            "reasoning": {"effort": "low"},
            "store": False,
            # Explicit with no breakpoints: no cache writes, which cost 1.25 times the listed price.
            "prompt_cache_options": {"mode": "explicit"},
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "answer",
                    "strict": True,
                    "schema": schema,
                }
            },
        },
    ).json()
    content = [c for item in reply.get("output", []) for c in item.get("content") or []]
    text = "".join(c["text"] for c in content if c.get("type") == "output_text")
    problem = None
    if reply.get("status") == "incomplete":
        problem = _too_long(model)
    elif not text:
        problem = _refused(model)
    usage = reply.get("usage") or {}
    return Reply(text, usage.get("input_tokens", 0), usage.get("output_tokens", 0), problem)


def _local(user_id, model, system, prompt, schema, max_tokens):  # noqa: ANN001, ANN202
    url = local_server_url(user_id, model.provider)
    reply = http.request(
        model.provider,
        "POST",
        f"{url}/v1/chat/completions",
        timeout=600,
        json={
            "model": model.name,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": schema},
            },
        },
    ).json()
    return Reply(reply["choices"][0]["message"]["content"])


def _claude_cli(user_id, model, system, prompt, schema, max_tokens):  # noqa: ANN001, ANN202, ARG001
    """The person's own signed-in Claude Code, with tools, settings and project files switched off."""
    command = [
        "claude",
        "-p",
        "--model",
        model.name,
        "--output-format",
        "json",
        "--tools",
        "",
        "--safe-mode",
        "--system-prompt",
        system,
        "--json-schema",
        json.dumps(schema),
    ]
    try:
        done = subprocess.run(
            command, input=prompt, capture_output=True, text=True, timeout=600, cwd="/"
        )
    except subprocess.TimeoutExpired as error:
        raise LucidError(504, "provider_timeout", "Claude Code took too long to answer.") from error
    except FileNotFoundError as error:
        raise LucidError(
            424, "missing_cli", "Claude Code isn't installed on this computer."
        ) from error
    try:
        reply = json.loads(done.stdout)
    except ValueError:
        reply = {}
    if done.returncode or reply.get("is_error") or not reply:
        raise LucidError(
            502, "provider_failed", "Claude Code failed. Run `claude` once to check its sign-in."
        )
    structured = reply.get("structured_output")
    return Reply(json.dumps(structured) if structured else reply.get("result", ""))
