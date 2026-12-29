import json

import httpx
import pytest
from fakes import GEMINI, gemini_reply

from lucid_core import config, llm
from lucid_core.budget import Meter
from lucid_core.db import read_session
from lucid_core.errors import LucidError
from lucid_core.models import ProviderCredential

HOSTED = {
    "LUCID_DEPLOYMENT_MODE": "hosted",
    "LUCID_WEBAUTHN_RP_ID": "lucid.example.test",
    "LUCID_PUBLIC_ORIGIN": "https://lucid.example.test",
    "LUCID_OLLAMA_ALLOWLIST": "http://100.64.0.9:11434",
}
SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"],
    "additionalProperties": False,
}


def sign_in(client):
    from conftest import OWNER, PASSWORD

    reply = client.post("/api/auth/login", json={"email": OWNER, "password": PASSWORD})
    client.headers["X-CSRF-Token"] = reply.json()["csrf_token"]
    return client


def models(client):
    return {m["id"]: m for m in client.get("/api/settings/models").json()}


def test_local_mode_offers_claude_code_and_running_ollama(make_client, owner_env, web, monkeypatch):
    monkeypatch.setattr(llm.shutil, "which", lambda name: f"/bin/{name}")
    web.on("GET", "http://localhost:11434/v1/models", {"data": [{"id": "qwen4:8b"}]})
    found = models(sign_in(make_client(**owner_env, GEMINI_API_KEY="g")))
    assert found["claude-cli:sonnet"]["available"]
    assert found["ollama:qwen4:8b"]["available"]
    assert found["lmstudio"]["available"] is False
    assert found["gemini:gemini-3.5-flash-lite"]["available"]
    assert found["openai:gpt-6-luna"] | {"price": 0} == {
        "id": "openai:gpt-6-luna",
        "provider": "openai",
        "label": "GPT-6 Luna",
        "kind": "api",
        "available": False,
        "reason": "OpenAI key needed",
        "price": 0,
        "primary": None,
        "has_key": None,
    }
    assert found["fish:s3-pro"]["primary"] and not found["fish:s3-pro"]["available"]
    assert found["chatgpt:signin"]["available"] is False


def test_hosted_mode_blocks_claude_code_localhost_and_chatgpt(
    make_client, owner_env, web, monkeypatch
):
    monkeypatch.setattr(llm.shutil, "which", lambda name: f"/bin/{name}")
    client = sign_in(make_client(**owner_env, **HOSTED))
    found = models(client)
    for blocked in ("claude-cli:sonnet", "ollama", "lmstudio", "chatgpt:signin"):
        assert found[blocked]["available"] is False, blocked
        assert found[blocked]["reason"]
    assert web.requests == []  # nothing on localhost was even probed

    for url in (
        "http://localhost:11434",
        "http://169.254.169.254",
        "http://100.64.0.9.evil.test:11434",
    ):
        assert client.patch("/api/settings", json={"ollama_url": url}).status_code == 403
    assert (
        client.patch("/api/settings", json={"ollama_url": "http://100.64.0.9:11434"}).status_code
        == 200
    )
    web.on("GET", "http://100.64.0.9:11434/v1/models", {"data": [{"id": "qwen4:8b"}]})
    assert models(client)["ollama:qwen4:8b"]["available"]


def test_hosted_mode_refuses_blocked_models_even_if_asked_directly(make_client, owner_env, web):
    sign_in(make_client(**owner_env, **HOSTED))
    with pytest.raises(LucidError) as error:
        llm.find_model("claude-cli:sonnet")
    assert error.value.status == 403
    with pytest.raises(LucidError):
        llm.complete_json("nobody", llm.find_model("ollama:x"), "s", "p", SCHEMA, 10, Meter())
    assert web.requests == []


def test_saved_key_is_encrypted_used_and_never_echoed(api, web):
    secret = "sk-very-secret-1234"
    reply = api.put("/api/settings/providers/gemini", json={"key": secret})
    assert reply.json() == {"provider": "gemini", "source": "saved", "key_hint": "…1234"}
    listed = api.get("/api/settings/providers")
    assert (
        secret
        not in listed.text + api.get("/api/settings").text + api.get("/api/settings/models").text
    )
    with read_session() as session:
        row = session.query(ProviderCredential).one()
        assert secret.encode() not in row.ciphertext
    web.on("POST", GEMINI, gemini_reply({"ok": True}, 1000, 100))
    data, cost = llm.complete_json(row.user_id, llm.MODELS[0], "sys", "hi", SCHEMA, 50, Meter())
    assert data == {"ok": True}
    assert cost == 550  # 1000 x $0.30/M + 100 x $2.50/M
    assert web.calls(GEMINI)[0].headers["x-goog-api-key"] == secret
    assert secret not in str(web.calls(GEMINI)[0].url)
    assert api.delete("/api/settings/providers/gemini").status_code == 204
    with pytest.raises(LucidError) as error:
        llm.complete_json(row.user_id, llm.MODELS[0], "sys", "hi", SCHEMA, 50, Meter())
    assert error.value.code == "missing_key"


def test_saving_without_a_vault_key_is_an_error_not_plaintext(make_client, owner_env):
    client = sign_in(make_client(**owner_env, LUCID_VAULT_KEY=""))
    reply = client.put("/api/settings/providers/gemini", json={"key": "sk-very-secret-1234"})
    assert (reply.status_code, reply.json()["detail"]["code"]) == (503, "vault_missing")


@pytest.mark.parametrize(
    ("status", "code"), [(401, "key_rejected"), (429, "quota"), (500, "provider_failed")]
)
def test_provider_failures_become_plain_errors(api, web, status, code):
    api.put("/api/settings/providers/openai", json={"key": "sk-very-secret-1234"})
    web.on(
        "POST",
        "https://api.openai.com/",
        httpx.Response(status, json={"error": "sk-very-secret-1234"}),
    )
    user_id = api.get("/api/auth/me").json()["user"]["id"]
    with pytest.raises(LucidError) as error:
        llm.complete_json(
            user_id, llm.find_model("openai:gpt-6-luna"), "s", "p", SCHEMA, 10, Meter()
        )
    assert error.value.code == code
    assert "secret" not in error.value.message


def test_openai_reads_text_after_a_reasoning_item(api, web):
    api.put("/api/settings/providers/openai", json={"key": "sk-very-secret-1234"})
    web.on(
        "POST",
        "https://api.openai.com/v1/responses",
        {
            "status": "completed",
            "output": [
                {"type": "reasoning", "summary": []},
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps({"ok": True})}],
                },
            ],
            "usage": {"input_tokens": 10, "output_tokens": 4},
        },
    )
    user_id = api.get("/api/auth/me").json()["user"]["id"]
    model = llm.find_model("openai:gpt-6.1-terra")
    assert llm.complete_json(user_id, model, "s", "p", SCHEMA, 10, Meter()) == ({"ok": True}, 30)
    sent = json.loads(web.calls("https://api.openai.com/")[-1].content)
    assert sent["prompt_cache_options"] == {"mode": "explicit"}  # or cache writes cost extra


def test_cut_off_answer_is_reported_not_parsed(api, web):
    api.put("/api/settings/providers/gemini", json={"key": "sk-very-secret-1234"})
    web.on("POST", GEMINI, gemini_reply({"ok": True}, finish="MAX_TOKENS"))
    user_id = api.get("/api/auth/me").json()["user"]["id"]
    with pytest.raises(LucidError) as error:
        llm.complete_json(user_id, llm.MODELS[0], "s", "p", SCHEMA, 10, Meter())
    assert error.value.code == "too_long"


def anthropic_stream(text, stop="end_turn"):
    """The events the Messages API streams for one text answer."""
    import httpx2

    start = {"id": "m", "type": "message", "role": "assistant", "model": "claude-haiku-5-5", "content": [],
             "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1000, "output_tokens": 1}}  # fmt: skip
    events = [
        {"type": "message_start", "message": start},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop, "stop_sequence": None},
            "usage": {"output_tokens": 100},
        },
        {"type": "message_stop"},
    ]
    body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
    return httpx2.Response(200, text=body, headers={"content-type": "text/event-stream"})


@pytest.fixture
def claude(user, monkeypatch):
    """Runs one real SDK call against a pretend Anthropic. Returns the caller and what it sent."""
    import httpx2

    from lucid_core import http

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    config.get_settings.cache_clear()
    sent = []

    def ask(reply, model="anthropic:claude-haiku-5-5"):
        def answer(request):
            sent.append(json.loads(request.read()))
            return reply

        monkeypatch.setattr(http, "anthropic_transport", httpx2.MockTransport(answer))
        return llm.complete_json(
            user.id, llm.find_model(model), "be brief", "hi", SCHEMA, 100, Meter()
        )

    ask.sent = sent
    return ask


def test_anthropic_answers_through_the_real_sdk(claude):
    data, cost = claude(anthropic_stream('{"ok": true}'))
    assert data == {"ok": True}
    assert cost == 150  # 1000 in at $0.10 + 100 out at $0.50 per million
    assert claude.sent[0]["system"] == "be brief"
    assert claude.sent[0]["stream"] is True


@pytest.mark.parametrize(("stop", "code"), [("refusal", "refused"), ("max_tokens", "too_long")])
def test_anthropic_unfinished_answers_are_errors(claude, stop, code):
    with pytest.raises(LucidError) as caught:
        claude(anthropic_stream('{"ok": tr', stop))
    assert caught.value.code == code


def test_anthropic_rejected_key(claude):
    import httpx2

    with pytest.raises(LucidError) as caught:
        claude(
            httpx2.Response(401, json={"error": {"type": "authentication_error", "message": "x"}})
        )
    assert caught.value.code == "key_rejected"
