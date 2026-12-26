"""End-to-end FastAPI AsyncClient tests covering auth, ingestion, FTS5, CRUD, queues, SSE, RSS, OpenAPI."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from httpx import AsyncClient

from kural_api.deps import DEV_DEFAULT_PASSWORD
from kural_api.export_openapi import export_openapi_schema
from kural_daemon.cli import collect_daemon_health
from kural_daemon.cli import main as daemon_main


@pytest.mark.asyncio
async def test_auth_cookie_pat_and_health(api_client: AsyncClient) -> None:
    # Public health works unauthenticated
    health = await api_client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    tool_names = {t["name"] for t in body["tools"]}
    assert {"yt-dlp", "ffmpeg", "claude", "ollama", "lmstudio"} <= tool_names

    # Protected route requires auth
    unauth = await api_client.get("/api/auth/me")
    assert unauth.status_code == 401

    # Login sets HttpOnly cookie
    login = await api_client.post(
        "/api/auth/login",
        json={"email": "admin@kural.local", "password": DEV_DEFAULT_PASSWORD},
    )
    assert login.status_code == 200
    assert "kural_session" in login.cookies

    me = await api_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "admin@kural.local"

    # Create PAT token, authenticate with Bearer header after logout, then revoke
    pat_resp = await api_client.post(
        "/api/auth/tokens",
        json={"name": "Comet Extension", "scopes": ["read", "pace", "ingest"]},
    )
    assert pat_resp.status_code == 201
    pat_data = pat_resp.json()
    pat_token = pat_data["plaintext_token"]
    assert pat_token.startswith("kural_pat_")

    listed = await api_client.get("/api/auth/tokens")
    assert listed.status_code == 200
    assert any(t["id"] == pat_data["id"] for t in listed.json())

    # Logout clears cookie session
    logout = await api_client.post("/api/auth/logout")
    assert logout.status_code == 204
    assert (await api_client.get("/api/auth/me")).status_code == 401

    # PAT works without cookie
    me_pat = await api_client.get("/api/auth/me", headers={"Authorization": f"Bearer {pat_token}"})
    assert me_pat.status_code == 200

    # Revoke PAT -> stops working
    rev = await api_client.delete(
        f"/api/auth/tokens/{pat_data['id']}", headers={"Authorization": f"Bearer {pat_token}"}
    )
    assert rev.status_code == 204
    assert (
        await api_client.get("/api/auth/me", headers={"Authorization": f"Bearer {pat_token}"})
    ).status_code == 401


@pytest.mark.asyncio
async def test_videos_ingestion_fts5_search_summaries_qa_and_exports(
    authed_client: AsyncClient,
) -> None:
    # 1. Seed synthetic sample talks (idempotent)
    seed_resp = await authed_client.post("/api/videos/demo-seed")
    assert seed_resp.status_code == 200
    assert len(seed_resp.json()) == 2

    # 2. Ingest a new YouTube video with json3 captions (returns 202 Accepted)
    json3 = json.dumps(
        {
            "events": [
                {
                    "tStartMs": 0,
                    "dDurationMs": 3200,
                    "segs": [
                        {"utf8": "Mandukya", "tOffsetMs": 0},
                        {"utf8": " Upanishad", "tOffsetMs": 700},
                        {"utf8": " explains", "tOffsetMs": 1400},
                        {"utf8": " Turiya.", "tOffsetMs": 2200},
                    ],
                },
                {
                    "tStartMs": 5500,
                    "dDurationMs": 3000,
                    "segs": [
                        {"utf8": "Sakshi", "tOffsetMs": 0},
                        {"utf8": " Chaitanya", "tOffsetMs": 800},
                        {"utf8": " shines", "tOffsetMs": 1600},
                        {"utf8": " always.", "tOffsetMs": 2200},
                    ],
                },
            ]
        }
    )
    ingest = await authed_client.post(
        "/api/videos/ingest",
        json={
            "url": "https://youtu.be/Vedanta1234",
            "title": "Swami Sarvapriyananda — Mandukya Upanishad Turiya",
            "duration_sec": 300,
            "captions_raw": json3,
            "captions_format": "json3",
        },
    )
    assert ingest.status_code == 202, ingest.text
    ing_data = ingest.json()
    vid_id = ing_data["video_id"]
    assert ing_data["matched_preset_id"] == "pre_vedanta_sarvapriyananda"
    assert ing_data["deduplicated"] is False
    assert ing_data["transcript_id"] is not None

    # Deduplication on same YouTube ID
    dup = await authed_client.post(
        "/api/videos/ingest",
        json={"url": "https://www.youtube.com/watch?v=Vedanta1234"},
    )
    assert dup.status_code == 202
    assert dup.json()["video_id"] == vid_id
    assert dup.json()["deduplicated"] is True

    # 3. Video detail + Layer 2 overrides patch
    detail = await authed_client.get(f"/api/videos/{vid_id}")
    assert detail.status_code == 200
    assert detail.json()["effective_config"]["keyterm_pack_id"] == "ktp_advaita_vedanta"

    patched = await authed_client.patch(
        f"/api/videos/{vid_id}/overrides",
        json={"overrides": {"pacing": {"base_speed": 1.45, "pause_floor_ms": 260}}},
    )
    assert patched.status_code == 200
    assert patched.json()["effective_config"]["pacing"]["base_speed"] == 1.45
    assert patched.json()["effective_config"]["pacing"]["pause_floor_ms"] == 260

    # 4. Transcript fetch + lazy script transform
    trn = await authed_client.get(f"/api/videos/{vid_id}/transcript")
    assert trn.status_code == 200
    assert trn.json()["timestamp_granularity"] == "word"
    assert len(trn.json()["segments"]) == 2

    xform = await authed_client.post(
        f"/api/videos/{vid_id}/transcript/transform",
        json={"target_script": "english", "start_ms": 0, "end_ms": 9000},
    )
    assert xform.status_code == 200
    assert xform.json()["segments"][0]["text_english"] is not None

    # 5. FTS5 full-text search across ingested & seeded talks
    search_turiya = await authed_client.get("/api/search", params={"q": "Turiya"})
    assert search_turiya.status_code == 200
    assert any(h["video_id"] == vid_id for h in search_turiya.json()["hits"])

    search_thiruppavai = await authed_client.get("/api/search", params={"q": "Thiruppavai"})
    assert search_thiruppavai.status_code == 200
    assert len(search_thiruppavai.json()["hits"]) >= 1

    # 6. Summary + Q&A + ToS-violation rejection
    bad_summary = await authed_client.post(
        f"/api/videos/{vid_id}/summaries",
        json={"llm_provider": "antigravity_oauth"},
    )
    assert bad_summary.status_code == 400

    summary = await authed_client.post(
        f"/api/videos/{vid_id}/summaries",
        json={"prompt_template_id": "tpl_discourse_study"},
    )
    assert summary.status_code == 201, summary.text
    assert "Mandukya" in summary.json()["content_md"]

    qa = await authed_client.post(
        f"/api/videos/{vid_id}/qa",
        json={"question": "What does Mandukya Upanishad explain?"},
    )
    assert qa.status_code == 200
    assert len(qa.json()["citations"]) >= 1

    # 7. Exports (md, srt, vtt, json)
    for fmt, expected_marker in [
        ("md", "# Swami Sarvapriyananda"),
        ("srt", "00:00:00,000 -->"),
        ("vtt", "WEBVTT"),
        ("json", '"timestamp_granularity": "word"'),
    ]:
        exp = await authed_client.get(f"/api/videos/{vid_id}/export", params={"format": fmt})
        assert exp.status_code == 200, fmt
        assert expected_marker in exp.text


@pytest.mark.asyncio
async def test_config_crud_pacing_render_sse_queues_voice_cost_and_rss(
    authed_client: AsyncClient,
) -> None:
    # 1. Presets CRUD
    presets = await authed_client.get("/api/presets")
    assert presets.status_code == 200
    assert len(presets.json()) >= 3

    created_preset = await authed_client.post(
        "/api/presets",
        json={"name": "Custom Sanskrit Channel", "priority": 50, "auto_car_export": True},
    )
    assert created_preset.status_code == 201
    preset_id = created_preset.json()["id"]
    upd_preset = await authed_client.patch(f"/api/presets/{preset_id}", json={"priority": 45})
    assert upd_preset.status_code == 200
    assert upd_preset.json()["priority"] == 45
    assert (await authed_client.delete(f"/api/presets/{preset_id}")).status_code == 204

    # 2. Keyterm Packs CRUD (built-in packs each have 40 real terms)
    packs = await authed_client.get("/api/keyterm-packs")
    assert packs.status_code == 200
    pack_map = {p["name"]: p for p in packs.json()}
    assert len(pack_map["Advaita Vedanta"]["terms_json"]) == 40
    assert len(pack_map["Vaishnava & Tamil Pasurams"]["terms_json"]) == 40

    new_pack = await authed_client.post(
        "/api/keyterm-packs",
        json={"name": "Systems Engineering", "language_tags_json": ["en"], "terms_json": [{"term": "eBPF"}]},
    )
    assert new_pack.status_code == 201
    assert (await authed_client.delete(f"/api/keyterm-packs/{new_pack.json()['id']}")).status_code == 204

    # 3. Prompt Templates CRUD
    tpls = await authed_client.get("/api/prompt-templates")
    assert tpls.status_code == 200
    assert len(tpls.json()) >= 3

    new_tpl = await authed_client.post(
        "/api/prompt-templates",
        json={
            "name": "Flashcards",
            "kind": "summary",
            "system_prompt": "Make flashcards.",
            "user_prompt_template": "{{transcript}}",
        },
    )
    assert new_tpl.status_code == 201
    assert (await authed_client.delete(f"/api/prompt-templates/{new_tpl.json()['id']}")).status_code == 204

    # 4. Global Settings & Device Modules
    gs = await authed_client.patch("/api/settings", json={"settings": {"default_script_view": "native"}})
    assert gs.status_code == 200
    assert gs.json()["settings"]["default_script_view"] == "native"

    mod = await authed_client.put(
        "/api/devices/pwa_mobile/modules",
        json={
            "enabled_modules": {"read": True, "live_pace": True, "car_audio": True, "voice_accent": True},
            "default_tab": "car_audio",
            "compact_density": True,
        },
    )
    assert mod.status_code == 200
    assert mod.json()["enabled_modules"]["voice_accent"] is True

    # 5. Seed demo talk -> Pacing estimate -> Render job (202) -> Unified Job Status -> SSE stream
    seeded = (await authed_client.post("/api/videos/demo-seed")).json()
    vid_id = seeded[0]["id"]

    est = await authed_client.get(f"/api/videos/{vid_id}/pacing/estimate")
    assert est.status_code == 200
    assert est.json()["estimate"]["paced_duration_ms"] < est.json()["estimate"]["orig_duration_ms"]

    render = await authed_client.post(
        f"/api/videos/{vid_id}/render",
        json={"job_type": "car_m4a", "compute_target": "local_daemon", "in_rss_feed": True},
    )
    assert render.status_code == 202
    job_id = render.json()["id"]

    job_status = await authed_client.get(f"/api/jobs/{job_id}")
    assert job_status.status_code == 200
    assert job_status.json()["kind"] == "render"

    sse = await authed_client.get(f"/api/events/jobs/{job_id}", params={"once": "true"})
    assert sse.status_code == 200
    assert "event: status" in sse.text
    assert ": keepalive" in sse.text

    # 6. Batch queue create, list, pause, resume, cancel
    q_resp = await authed_client.post(
        "/api/queues",
        json={
            "name": "Margazhi Series",
            "source_type": "url_list",
            "urls": [
                "https://www.youtube.com/watch?v=demoDushy01",
                "https://www.youtube.com/watch?v=demoSarva01",
            ],
        },
    )
    assert q_resp.status_code == 201
    qid = q_resp.json()["id"]
    assert q_resp.json()["status"] == "running"
    assert len(q_resp.json()["items"]) == 2

    paused = await authed_client.post(f"/api/queues/{qid}/pause")
    assert paused.status_code == 200
    assert paused.json()["status"] == "paused"

    resumed = await authed_client.post(f"/api/queues/{qid}/resume")
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "running"

    cancelled = await authed_client.post(f"/api/queues/{qid}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    # 7. Voice mounted at /api/voice/* + Cost Ledger reconciliation
    v_prev = await authed_client.post(
        "/api/voice/jobs/preview",
        json={
            "video_id": vid_id,
            "audio_provider": "elevenlabs_vc_v2",
            "range_start_ms": 0,
            "range_end_ms": 120_000,
        },
    )
    assert v_prev.status_code == 201
    v_data = v_prev.json()
    v_confirm = await authed_client.post(
        f"/api/voice/jobs/{v_data['job']['id']}/confirm",
        json={
            "confirmation_token": v_data["confirmation_token"],
            "approved_max_cost_micros": v_data["estimated_full_cost_micros"],
        },
    )
    assert v_confirm.status_code == 200
    assert v_confirm.json()["status"] == "confirmed_queued"

    cost_sum = await authed_client.get("/api/cost/summary")
    assert cost_sum.status_code == 200
    assert cost_sum.json()["monthly_spent_micros"] > 0

    ledger = await authed_client.get("/api/cost/ledger")
    assert ledger.status_code == 200
    assert len(ledger.json()) >= 1

    # 8. Private RSS XML feed with token hash check
    bad_rss = await authed_client.get("/rss/invalid-token/feed.xml")
    assert bad_rss.status_code == 404

    rot = await authed_client.post("/api/auth/rss-token/rotate")
    assert rot.status_code == 200
    rss_resp = await authed_client.get(rot.json()["feed_url"])
    assert rss_resp.status_code == 200
    assert "application/rss+xml" in rss_resp.headers["content-type"]
    root = ET.fromstring(rss_resp.text)
    assert root.tag == "rss"
    assert root.attrib["version"] == "2.0"


def test_openapi_export_and_daemon_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out_file = tmp_path / "openapi.json"
    written = export_openapi_schema(out_file)
    assert written == out_file
    schema = json.loads(out_file.read_text(encoding="utf-8"))
    assert schema["info"]["title"] == "Kural Video Studio API"
    assert len(schema["paths"]) >= 30
    assert "/api/videos/ingest" in schema["paths"]
    assert "/api/voice/jobs/preview" in schema["paths"]
    assert "/api/voice/jobs/{job_id}/confirm" in schema["paths"]

    health = collect_daemon_health()
    assert health["status"] == "ok"
    assert health["service"] == "kural-daemon"
    assert daemon_main(["health"]) == 0
    captured = capsys.readouterr()
    assert '"service": "kural-daemon"' in captured.out


@pytest.mark.asyncio
async def test_extension_segments_ingest_delete_renders_devices_and_probes(
    authed_client: AsyncClient,
) -> None:
    # 1. Ingest with pre-parsed segments (Chrome/Comet extension handoff shape)
    ing = await authed_client.post(
        "/api/videos/ingest",
        json={
            "url": "https://www.youtube.com/watch?v=ExtSegTest1",
            "title": "Extension Segments Discourse",
            "channel_name": "Test Speaker",
            "duration_sec": 120,
            "timestamp_granularity": "word",
            "segments": [
                {
                    "seq": 0,
                    "start_ms": 0,
                    "end_ms": 3000,
                    "speaker": "Speaker 1",
                    "text_codemix": "Vanakkam friends, today we explore Advaita.",
                    "words_json": [{"w": "Vanakkam", "s": 0, "e": 600, "c": 0.98}],
                }
            ],
        },
    )
    assert ing.status_code == 202, ing.text
    vid_id = ing.json()["video_id"]
    assert ing.json()["status"] == "ready"
    assert ing.json()["transcript_id"] is not None

    trn = await authed_client.get(f"/api/videos/{vid_id}/transcript")
    assert trn.status_code == 200
    assert len(trn.json()["segments"]) == 1
    assert trn.json()["segments"][0]["words"][0]["w"] == "Vanakkam"

    # Malformed words_json is rejected with 422 and preserves prior active transcript
    bad_ing = await authed_client.post(
        "/api/videos/ingest",
        json={
            "url": "https://www.youtube.com/watch?v=ExtSegTest1",
            "segments": [{"seq": 0, "start_ms": 0, "end_ms": 1000, "text_codemix": "bad", "words": [{}]}],
        },
    )
    assert bad_ing.status_code == 422
    still_good = await authed_client.get(f"/api/videos/{vid_id}/transcript")
    assert still_good.status_code == 200
    assert still_good.json()["segments"][0]["words"][0]["w"] == "Vanakkam"

    # 2. List all device modules in one call
    mods = await authed_client.get("/api/devices/modules")
    assert mods.status_code == 200
    profiles = {m["device_profile"] for m in mods.json()}
    assert {"extension_desktop", "web_desktop", "pwa_mobile"} <= profiles

    # 3. Create render job, list renders, and cancel
    rj = await authed_client.post(
        f"/api/videos/{vid_id}/render",
        json={"job_type": "car_m4a", "compute_target": "local_daemon"},
    )
    assert rj.status_code == 202
    rj_id = rj.json()["id"]

    listed_rj = await authed_client.get("/api/renders", params={"video_id": vid_id})
    assert listed_rj.status_code == 200
    assert any(j["id"] == rj_id for j in listed_rj.json())

    cancelled_rj = await authed_client.post(f"/api/renders/{rj_id}/cancel")
    assert cancelled_rj.status_code == 200
    assert cancelled_rj.json()["status"] == "cancelled"

    # 4. Health LLM probes, daemon status, and pairing token
    ollama_probe = await authed_client.get("/api/health/llm/ollama")
    assert ollama_probe.status_code == 200
    assert ollama_probe.json()["target"] == "ollama"
    assert ollama_probe.json()["status"] in {"connected", "cors_blocked", "offline", "missing_key"}

    claude_probe = await authed_client.get("/api/health/llm/claude_cli")
    assert claude_probe.status_code == 200
    assert claude_probe.json()["target"] == "claude_cli"

    daemon_st = await authed_client.get("/api/daemon/status")
    assert daemon_st.status_code == 200
    assert "online" in daemon_st.json()

    pair_tok = await authed_client.post("/api/daemon/pair-token")
    assert pair_tok.status_code == 200
    assert pair_tok.json()["token"].startswith("kural_pair_")
    assert "kural-daemon pair" in pair_tok.json()["command"]

    # 5. Delete video cascades cleanly
    del_resp = await authed_client.delete(f"/api/videos/{vid_id}")
    assert del_resp.status_code == 204
    assert (await authed_client.get(f"/api/videos/{vid_id}")).status_code == 404
    assert (await authed_client.delete(f"/api/videos/{vid_id}")).status_code == 404
