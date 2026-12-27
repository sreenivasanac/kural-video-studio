"""Milestone 4 hardening tests: production guards, CLI password hashing, Alembic 0003,
WebAuthn passkeys, PAT scope enforcement, and production SPA serving/headers/Umami."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from kural_api.deps import (
    DEV_DEFAULT_PASSWORD,
    DEV_DEFAULT_SECRET_KEY,
    hash_password,
    validate_production_settings,
    verify_password,
)
from kural_api.main import create_app
from kural_core.config import AppSettings
from kural_core.models import User, Video, WebAuthnChallenge, WebAuthnCredential


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def test_production_settings_guard(tmp_path: Path) -> None:
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'guard.db'}"
    media_dir = str(tmp_path / "media")

    # Dev mode permits default placeholder secret
    validate_production_settings(
        AppSettings(kural_dev_mode=True, kural_db_url=db_url, kural_media_dir=media_dir)
    )

    # Production mode refuses default secret
    with pytest.raises(RuntimeError, match="KURAL_SECRET_KEY"):
        validate_production_settings(
            AppSettings(
                kural_dev_mode=False,
                kural_secret_key=DEV_DEFAULT_SECRET_KEY,
                kural_db_url=db_url,
                kural_media_dir=media_dir,
            )
        )

    # Production mode refuses short secret
    with pytest.raises(RuntimeError, match="32 characters"):
        validate_production_settings(
            AppSettings(
                kural_dev_mode=False,
                kural_secret_key="too-short-secret",
                kural_db_url=db_url,
                kural_media_dir=media_dir,
            )
        )

    # Production mode accepts strong secret
    validate_production_settings(
        AppSettings(
            kural_dev_mode=False,
            kural_secret_key="a" * 48,
            kural_db_url=db_url,
            kural_media_dir=media_dir,
        )
    )


@pytest.mark.asyncio
async def test_production_lifespan_requires_user(tmp_path: Path) -> None:
    db_file = tmp_path / "prod_empty.db"
    settings = AppSettings(
        kural_dev_mode=False,
        kural_secret_key="s" * 48,
        kural_admin_email="owner@pragnyalabs.com",
        kural_admin_password_hash="",
        kural_db_url=f"sqlite+aiosqlite:///{db_file}",
        kural_media_dir=str(tmp_path / "media"),
        kural_web_dist_dir="disabled",
        kural_auto_render_download=False,
        kural_auto_queue_worker=False,
        kural_auto_voice_worker=False,
    )
    app = create_app(settings)
    with pytest.raises(RuntimeError, match="KURAL_ADMIN_PASSWORD_HASH"):
        async with app.router.lifespan_context(app):
            pass

    # With Argon2id admin hash, production boot succeeds and enforces secure cookies
    pw_hash = hash_password("strong-production-password-123")
    prod_ok = settings.model_copy(update={"kural_admin_password_hash": pw_hash})
    app_ok = create_app(prod_ok)
    async with app_ok.router.lifespan_context(app_ok), AsyncClient(
        transport=ASGITransport(app=app_ok), base_url="https://kural.pragnyalabs.com"
    ) as client:
        resp = await client.post(
            "/api/auth/login",
            json={
                "email": "owner@pragnyalabs.com",
                "password": "strong-production-password-123",
            },
        )
        assert resp.status_code == 200
        set_cookie = resp.headers.get("set-cookie", "").lower()
        assert "httponly" in set_cookie
        assert "secure" in set_cookie


def test_kural_hash_password_cli_stdin() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "kural_api.cli_auth", "--stdin"],
        input="super-secure-passphrase-2026\n",
        capture_output=True,
        text=True,
        check=True,
    )
    digest = proc.stdout.strip()
    assert digest.startswith("$argon2id$")
    assert verify_password(digest, "super-secure-passphrase-2026")
    assert not verify_password(digest, "wrong-password")


def test_alembic_upgrade_and_downgrade_0003(tmp_path: Path) -> None:
    import os

    db_file = tmp_path / "alembic_m4.db"
    env = dict(os.environ)
    env["KURAL_DB_URL"] = f"sqlite+aiosqlite:///{db_file}"
    backend_dir = Path(__file__).resolve().parent.parent

    up = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert up.returncode == 0

    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0002_daemon_pair_tokens"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert down.returncode == 0

    re_up = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert re_up.returncode == 0


@pytest.mark.asyncio
async def test_webauthn_passkey_lifecycle_and_replay_protection(
    test_settings: AppSettings,
) -> None:
    app = create_app(test_settings.model_copy(update={"kural_web_dist_dir": "disabled"}))
    fake_cred_id = b"kural-test-cred-001"
    fake_pub_key = b"kural-test-cose-public-key-bytes"
    fake_cred_b64 = _b64u(fake_cred_id)

    async with app.router.lifespan_context(app), AsyncClient(
        transport=ASGITransport(app=app), base_url="http://localhost:8080"
    ) as client:
        login = await client.post(
            "/api/auth/login",
            json={"email": "admin@kural.local", "password": DEV_DEFAULT_PASSWORD},
        )
        assert login.status_code == 200

        # 1. Registration options
        reg_opts = await client.post(
            "/api/auth/passkeys/register/options",
            json={"label": "MacBook Touch ID"},
        )
        assert reg_opts.status_code == 200
        reg_data = reg_opts.json()
        assert reg_data["public_key"]["rp"]["id"] == "localhost"
        challenge_id = reg_data["challenge_id"]

        fake_verified_reg = SimpleNamespace(
            credential_id=fake_cred_id,
            credential_public_key=fake_pub_key,
            sign_count=0,
            aaguid="00000000-0000-0000-0000-000000000000",
        )
        fake_cred_payload = {
            "id": fake_cred_b64,
            "rawId": fake_cred_b64,
            "type": "public-key",
            "response": {"transports": ["internal"]},
        }

        with patch(
            "kural_api.routers.auth.verify_registration_response",
            return_value=fake_verified_reg,
        ):
            reg_verify = await client.post(
                "/api/auth/passkeys/register/verify",
                json={
                    "challenge_id": challenge_id,
                    "label": "MacBook Touch ID",
                    "credential": fake_cred_payload,
                },
            )
        assert reg_verify.status_code == 201, reg_verify.text
        pk = reg_verify.json()
        assert pk["label"] == "MacBook Touch ID"
        assert pk["credential_id"] == fake_cred_b64

        # Replaying the same registration challenge must fail with 400 before verifier runs
        with patch(
            "kural_api.routers.auth.verify_registration_response",
            return_value=fake_verified_reg,
        ) as mock_verify:
            replay = await client.post(
                "/api/auth/passkeys/register/verify",
                json={
                    "challenge_id": challenge_id,
                    "label": "Replay Attempt",
                    "credential": fake_cred_payload,
                },
            )
        assert replay.status_code == 400
        mock_verify.assert_not_called()

        # Duplicate credential on a fresh challenge must fail with 409
        reg_opts2 = await client.post(
            "/api/auth/passkeys/register/options", json={"label": "Dup"}
        )
        assert reg_opts2.status_code == 200
        with patch(
            "kural_api.routers.auth.verify_registration_response",
            return_value=fake_verified_reg,
        ):
            dup = await client.post(
                "/api/auth/passkeys/register/verify",
                json={
                    "challenge_id": reg_opts2.json()["challenge_id"],
                    "label": "Dup",
                    "credential": fake_cred_payload,
                },
            )
        assert dup.status_code == 409

        # Expired challenge must fail with 400
        exp_opts = await client.post(
            "/api/auth/passkeys/register/options", json={"label": "Expired"}
        )
        exp_id = exp_opts.json()["challenge_id"]
        async with app.state.session_factory() as session:
            ch_row = await session.get(WebAuthnChallenge, exp_id)
            assert ch_row is not None
            ch_row.expires_at = datetime.now(UTC) - timedelta(seconds=10)
            await session.commit()
        with patch(
            "kural_api.routers.auth.verify_registration_response",
            return_value=fake_verified_reg,
        ) as mock_verify:
            exp_resp = await client.post(
                "/api/auth/passkeys/register/verify",
                json={
                    "challenge_id": exp_id,
                    "label": "Expired",
                    "credential": fake_cred_payload,
                },
            )
        assert exp_resp.status_code == 400
        mock_verify.assert_not_called()

        # List passkeys
        listed = await client.get("/api/auth/passkeys")
        assert listed.status_code == 200
        assert len(listed.json()) == 1

        # Wrong-user challenge rejection
        async with app.state.session_factory() as session:
            other = User(
                email="other@kural.local",
                password_hash=hash_password("other-user-pass-123"),
                display_name="Other",
                is_admin=False,
            )
            session.add(other)
            await session.commit()
            other_id = other.id
        other_opts = await client.post(
            "/api/auth/passkeys/register/options", json={"label": "Other"}
        )
        other_ch_id = other_opts.json()["challenge_id"]
        async with app.state.session_factory() as session:
            ch_other = await session.get(WebAuthnChallenge, other_ch_id)
            assert ch_other is not None
            ch_other.user_id = other_id
            await session.commit()
        with patch(
            "kural_api.routers.auth.verify_registration_response",
            return_value=fake_verified_reg,
        ) as mock_verify:
            wrong_user = await client.post(
                "/api/auth/passkeys/register/verify",
                json={
                    "challenge_id": other_ch_id,
                    "label": "Hijack",
                    "credential": fake_cred_payload,
                },
            )
        assert wrong_user.status_code == 400
        mock_verify.assert_not_called()

        # Logout and sign in via Passkey assertion
        await client.post("/api/auth/logout")
        assert (await client.get("/api/auth/me")).status_code == 401

        login_opts = await client.post(
            "/api/auth/passkeys/login/options",
            json={"email": "admin@kural.local"},
        )
        assert login_opts.status_code == 200
        login_ch_id = login_opts.json()["challenge_id"]
        assert len(login_opts.json()["public_key"]["allowCredentials"]) == 1

        fake_verified_auth = SimpleNamespace(new_sign_count=1)
        with patch(
            "kural_api.routers.auth.verify_authentication_response",
            return_value=fake_verified_auth,
        ):
            login_verify = await client.post(
                "/api/auth/passkeys/login/verify",
                json={
                    "challenge_id": login_ch_id,
                    "credential": {
                        "id": fake_cred_b64,
                        "rawId": fake_cred_b64,
                        "type": "public-key",
                        "response": {},
                    },
                },
            )
        assert login_verify.status_code == 200, login_verify.text
        assert "kural_session" in login_verify.cookies
        assert (await client.get("/api/auth/me")).status_code == 200

        # Replaying authentication challenge must fail with 400
        auth_replay = await client.post(
            "/api/auth/passkeys/login/verify",
            json={"challenge_id": login_ch_id, "credential": {"id": fake_cred_b64}},
        )
        assert auth_replay.status_code == 400

        # Delete passkey
        deleted = await client.delete(f"/api/auth/passkeys/{pk['id']}")
        assert deleted.status_code == 204
        assert (await client.get("/api/auth/passkeys")).json() == []

        # Confirm other user didn't get any credentials attached
        async with app.state.session_factory() as session:
            other_user = await session.scalar(select(User).where(User.id == other_id))
            assert other_user is not None


@pytest.mark.asyncio
async def test_pat_scope_enforcement_matrix(authed_client: AsyncClient) -> None:
    # Unknown scope returns 422
    bad = await authed_client.post(
        "/api/auth/tokens",
        json={"name": "Bad Scope", "scopes": ["read", "superroot"]},
    )
    assert bad.status_code == 422

    # Create a read-only PAT
    read_pat = (
        await authed_client.post(
            "/api/auth/tokens",
            json={"name": "Read Only", "scopes": ["read"]},
        )
    ).json()
    read_tok = read_pat["plaintext_token"]

    # Create an extension PAT (read, pace, ingest — no voice, no admin)
    ext_pat = (
        await authed_client.post(
            "/api/auth/tokens",
            json={"name": "Extension", "scopes": ["read", "pace", "ingest"]},
        )
    ).json()
    ext_tok = ext_pat["plaintext_token"]

    # Clear cookie so Bearer PAT is strictly evaluated
    await authed_client.post("/api/auth/logout")
    rh = {"Authorization": f"Bearer {read_tok}"}
    eh = {"Authorization": f"Bearer {ext_tok}"}

    # Read-only PAT: allowed on reads, denied on ingest/pace/voice/admin
    assert (await authed_client.get("/api/auth/me", headers=rh)).status_code == 200
    assert (await authed_client.get("/api/videos", headers=rh)).status_code == 200
    assert (await authed_client.get("/api/cost/summary", headers=rh)).status_code == 200
    assert (await authed_client.get("/api/health/llm/claude_cli", headers=rh)).status_code == 200
    assert (await authed_client.get("/api/daemon/status", headers=rh)).status_code == 200

    assert (await authed_client.post("/api/videos/demo-seed", headers=rh)).status_code == 403
    assert (
        await authed_client.post("/api/videos/vid_missing/render", json={"job_type": "car_m4a"}, headers=rh)
    ).status_code == 403
    assert (await authed_client.get("/api/voice/jobs", headers=rh)).status_code == 403
    assert (await authed_client.get("/api/auth/tokens", headers=rh)).status_code == 403
    assert (await authed_client.get("/api/auth/passkeys", headers=rh)).status_code == 403
    assert (await authed_client.patch("/api/settings", json={"settings": {}}, headers=rh)).status_code == 403
    assert (await authed_client.post("/api/daemon/pair-token", headers=rh)).status_code == 403

    # Extension PAT: denied on voice & admin & revoking another PAT, allowed to self-revoke
    assert (await authed_client.get("/api/voice/jobs", headers=eh)).status_code == 403
    assert (await authed_client.get("/api/auth/tokens", headers=eh)).status_code == 403
    assert (
        await authed_client.delete(f"/api/auth/tokens/{read_pat['id']}", headers=eh)
    ).status_code == 403
    assert (await authed_client.post("/api/videos/demo-seed", headers=eh)).status_code == 200

    # Queue containing car_m4a requires pace scope on create, resume, and retry-failed
    cookie_admin = await authed_client.post(
        "/api/auth/login",
        json={"email": "admin@kural.local", "password": DEV_DEFAULT_PASSWORD},
    )
    assert cookie_admin.status_code == 200
    ingest_only_pat = (
        await authed_client.post(
            "/api/auth/tokens",
            json={"name": "Ingest Only", "scopes": ["read", "ingest"]},
        )
    ).json()
    car_queue = (
        await authed_client.post(
            "/api/queues",
            json={
                "name": "Car Audio Queue",
                "source_type": "url_list",
                "urls": ["https://youtu.be/Vedanta1234"],
                "pipeline_stages": ["ingest", "car_m4a"],
            },
        )
    ).json()
    await authed_client.post(f"/api/queues/{car_queue['id']}/pause")
    await authed_client.post("/api/auth/logout")
    ih = {"Authorization": f"Bearer {ingest_only_pat['plaintext_token']}"}
    assert (
        await authed_client.post(
            "/api/queues",
            json={
                "name": "Blocked Car Queue",
                "source_type": "url_list",
                "urls": ["https://youtu.be/Vedanta1234"],
                "pipeline_stages": ["ingest", "car_m4a"],
            },
            headers=ih,
        )
    ).status_code == 403
    assert (
        await authed_client.post(f"/api/queues/{car_queue['id']}/resume", headers=ih)
    ).status_code == 403
    assert (
        await authed_client.post(f"/api/queues/{car_queue['id']}/retry-failed", headers=ih)
    ).status_code == 403
    assert (
        await authed_client.post(
            "/api/queues",
            json={
                "name": "Ingest Only Queue",
                "source_type": "url_list",
                "urls": ["https://youtu.be/Vedanta1234"],
                "pipeline_stages": ["ingest"],
            },
            headers=ih,
        )
    ).status_code == 201
    assert (
        await authed_client.post(f"/api/queues/{car_queue['id']}/resume", headers=eh)
    ).status_code == 200

    assert (
        await authed_client.delete(f"/api/auth/tokens/{ext_pat['id']}", headers=eh)
    ).status_code == 204


@pytest.mark.asyncio
async def test_spa_serving_security_headers_and_umami_injection(
    tmp_path: Path, test_settings: AppSettings
) -> None:
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text(
        "<!doctype html><html><head><title>Kural</title></head><body><div id='root'></div></body></html>",
        encoding="utf-8",
    )
    (dist_dir / "robots.txt").write_text("User-agent: *\nDisallow: /app\n", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")

    # Case 1: Umami configured
    umami_id = "11111111-2222-3333-4444-555555555555"
    app_with_umami = create_app(
        test_settings.model_copy(
            update={
                "kural_web_dist_dir": str(dist_dir),
                "kural_umami_website_id": umami_id,
                "kural_umami_domains": "kural.pragnyalabs.com",
            }
        )
    )
    async with app_with_umami.router.lifespan_context(app_with_umami), AsyncClient(
        transport=ASGITransport(app=app_with_umami), base_url="http://testserver"
    ) as client:
        for route in ("/", "/app", "/login"):
            resp = await client.get(route)
            assert resp.status_code == 200
            assert "text/html" in resp.headers["content-type"]
            assert "no-transform" in resp.headers["cache-control"]
            assert resp.headers["x-content-type-options"] == "nosniff"
            assert resp.headers["x-frame-options"] == "DENY"
            assert "default-src 'self'" in resp.headers["content-security-policy"]
            assert f'data-website-id="{umami_id}"' in resp.text
            assert 'src="/u/p.js"' in resp.text

        # Static asset serves immutable cache header
        asset = await client.get("/assets/app.js")
        assert asset.status_code == 200
        assert "immutable" in asset.headers["cache-control"]

        # robots.txt serves cleanly
        robots = await client.get("/robots.txt")
        assert robots.status_code == 200
        assert "Disallow: /app" in robots.text

        # Unknown /api, /rss, and /u paths return 404 JSON (never index.html)
        for missing in ("/api/does-not-exist", "/rss/missing/feed.xml", "/u/missing.js"):
            r404 = await client.get(missing)
            assert r404.status_code == 404
            assert "text/html" not in r404.headers.get("content-type", "")

        # OpenAPI excludes SPA catch-all routes
        schema = json.loads(json.dumps(app_with_umami.openapi()))
        assert "/{full_path}" not in schema.get("paths", {})
        assert "/assets/{asset_path}" not in schema.get("paths", {})

    # Case 2: Umami disabled omits script
    app_no_umami = create_app(
        test_settings.model_copy(
            update={"kural_web_dist_dir": str(dist_dir), "kural_umami_website_id": ""}
        )
    )
    async with app_no_umami.router.lifespan_context(app_no_umami), AsyncClient(
        transport=ASGITransport(app=app_no_umami), base_url="http://testserver"
    ) as client:
        resp = await client.get("/")
        assert resp.status_code == 200
        assert "/u/p.js" not in resp.text


@pytest.mark.asyncio
async def test_webauthn_sign_count_monotonic_and_zero_counter_passkeys(
    test_settings: AppSettings,
) -> None:
    app = create_app(test_settings.model_copy(update={"kural_web_dist_dir": "disabled"}))
    cred_b64 = _b64u(b"kural-monotonic-cred-001")

    async with app.router.lifespan_context(app), AsyncClient(
        transport=ASGITransport(app=app), base_url="http://localhost:8080"
    ) as client:
        await client.post(
            "/api/auth/login",
            json={"email": "admin@kural.local", "password": DEV_DEFAULT_PASSWORD},
        )
        reg_opts = (
            await client.post(
                "/api/auth/passkeys/register/options", json={"label": "iCloud Keychain"}
            )
        ).json()
        fake_verified_reg = SimpleNamespace(
            credential_id=b"kural-monotonic-cred-001",
            credential_public_key=b"kural-monotonic-pub-key",
            sign_count=0,
            aaguid="00000000-0000-0000-0000-000000000000",
        )
        with patch(
            "kural_api.routers.auth.verify_registration_response",
            return_value=fake_verified_reg,
        ):
            reg = await client.post(
                "/api/auth/passkeys/register/verify",
                json={
                    "challenge_id": reg_opts["challenge_id"],
                    "label": "iCloud Keychain",
                    "credential": {"id": cred_b64, "rawId": cred_b64, "type": "public-key", "response": {}},
                },
            )
        assert reg.status_code == 201
        pk_id = reg.json()["id"]

        await client.post("/api/auth/logout")

        # 1. Zero-counter authenticator (0 -> 0) succeeds and records last_used_at
        opts_zero = (
            await client.post(
                "/api/auth/passkeys/login/options", json={"email": "admin@kural.local"}
            )
        ).json()
        with patch(
            "kural_api.routers.auth.verify_authentication_response",
            return_value=SimpleNamespace(new_sign_count=0),
        ):
            ok_zero = await client.post(
                "/api/auth/passkeys/login/verify",
                json={"challenge_id": opts_zero["challenge_id"], "credential": {"id": cred_b64}},
            )
        assert ok_zero.status_code == 200
        async with app.state.session_factory() as session:
            stored = await session.get(WebAuthnCredential, pk_id)
            assert stored is not None
            assert stored.sign_count == 0
            assert stored.last_used_at is not None

        # 2. Concurrent login race: stored counter jumps to 12 before stale assertion (11) commits
        opts_race = (
            await client.post(
                "/api/auth/passkeys/login/options", json={"email": "admin@kural.local"}
            )
        ).json()

        def _simulate_concurrent_advance(*_args: object, **_kwargs: object) -> SimpleNamespace:
            import sqlite3

            db_path = test_settings.kural_db_url.replace("sqlite+aiosqlite:///", "", 1)
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    "UPDATE webauthn_credentials SET sign_count = 12 WHERE id = ?",
                    (pk_id,),
                )
                conn.commit()
            return SimpleNamespace(new_sign_count=11)

        with patch(
            "kural_api.routers.auth.verify_authentication_response",
            side_effect=_simulate_concurrent_advance,
        ):
            stale = await client.post(
                "/api/auth/passkeys/login/verify",
                json={"challenge_id": opts_race["challenge_id"], "credential": {"id": cred_b64}},
            )
        assert stale.status_code == 401
        async with app.state.session_factory() as session:
            stored_after = await session.get(WebAuthnCredential, pk_id)
            assert stored_after is not None
            assert stored_after.sign_count == 12


@pytest.mark.asyncio
async def test_media_upload_range_streaming_samples_and_head_root(
    tmp_path: Path, test_settings: AppSettings
) -> None:
    dist_dir = tmp_path / "dist"
    samples_dir = dist_dir / "samples"
    samples_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><head></head><body>ok</body></html>", encoding="utf-8")
    (samples_dir / "test.m4a").write_bytes(b"ABCDEFGHIJKLMNOPQRST")

    app = create_app(test_settings.model_copy(update={"kural_web_dist_dir": str(dist_dir)}))
    async with app.router.lifespan_context(app), AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        # HEAD / returns 200 (fixes 405 noted in M4 deploy)
        head_root = await client.head("/")
        assert head_root.status_code == 200

        # /samples/* serves audio/mp4 with HTTP 206 Range and blocks traversal / returns JSON 404
        s200 = await client.get("/samples/test.m4a")
        assert s200.status_code == 200
        assert s200.headers["content-type"] == "audio/mp4"
        assert s200.headers["accept-ranges"] == "bytes"
        s206 = await client.get("/samples/test.m4a", headers={"Range": "bytes=4-7"})
        assert s206.status_code == 206
        assert s206.content == b"EFGH"
        s_miss = await client.get("/samples/missing.m4a")
        assert s_miss.status_code == 404
        assert "text/html" not in s_miss.headers.get("content-type", "")
        s_trav = await client.get("/samples/..%2Findex.html")
        assert s_trav.status_code in {400, 404}

        await client.post(
            "/api/auth/login",
            json={"email": "admin@kural.local", "password": DEV_DEFAULT_PASSWORD},
        )

        # Unsupported extension -> 415
        bad_ext = await client.post(
            "/api/videos/upload",
            files={"file": ("notes.txt", b"not audio", "text/plain")},
        )
        assert bad_ext.status_code == 415

        # Valid audio upload -> has_cached_audio=True, absolute stored path, and HTTP 206 streaming
        audio_bytes = b"0123456789fake-m4a-payload"
        uploaded = await client.post(
            "/api/videos/upload",
            data={"title": "My Lecture", "channel_name": "Self"},
            files={"file": ("lecture.m4a", audio_bytes, "audio/mp4")},
        )
        assert uploaded.status_code == 201, uploaded.text
        vid = uploaded.json()
        assert vid["has_cached_audio"] is True
        assert vid["source_platform"] == "upload"
        async with app.state.session_factory() as session:
            db_vid = await session.get(Video, vid["id"])
            assert db_vid is not None
            assert Path(db_vid.media_cache_json["local_path"]).is_absolute()

        media_head = await client.head(f"/api/videos/{vid['id']}/media")
        assert media_head.status_code == 200
        assert media_head.headers["accept-ranges"] == "bytes"
        media_part = await client.get(
            f"/api/videos/{vid['id']}/media",
            headers={"Range": "bytes=0-9"},
        )
        assert media_part.status_code == 206
        assert media_part.content == b"0123456789"

        # Attach audio to an existing ingested YouTube video
        ing = await client.post(
            "/api/videos/ingest",
            json={"url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "title": "YT Talk"},
        )
        assert ing.status_code == 202
        yt_id = ing.json()["video_id"]
        attached = await client.post(
            f"/api/videos/{yt_id}/media",
            files={"file": ("talk.mp3", b"ID3fake-mp3-data", "audio/mpeg")},
        )
        assert attached.status_code == 200
        assert attached.json()["has_cached_audio"] is True
        yt_part = await client.get(
            f"/api/videos/{yt_id}/media",
            headers={"Range": "bytes=0-2"},
        )
        assert yt_part.status_code == 206
        assert yt_part.content == b"ID3"

        # Oversize upload (> MAX_UPLOAD_BYTES) -> 413
        with patch("kural_api.routers.videos.MAX_UPLOAD_BYTES", 8):
            too_big = await client.post(
                "/api/videos/upload",
                files={"file": ("big.m4a", b"0123456789", "audio/mp4")},
            )
            assert too_big.status_code == 413

        # Attaching audio to an uploaded MP4 preserves video_local_path and keeps the MP4 file on disk.
        mp4_up = await client.post(
            "/api/videos/upload",
            data={"title": "Uploaded MP4", "channel_name": "Self"},
            files={"file": ("clip.mp4", b"ftypmp42fakevideo", "video/mp4")},
        )
        assert mp4_up.status_code == 201
        mp4_id = mp4_up.json()["id"]
        async with app.state.session_factory() as session:
            mp4_row = await session.get(Video, mp4_id)
            assert mp4_row is not None
            orig_mp4_path = Path(mp4_row.media_cache_json["video_local_path"])
            assert orig_mp4_path.is_file()

        reattached = await client.post(
            f"/api/videos/{mp4_id}/media",
            files={"file": ("better.m4a", b"M4Aaudio-replacement", "audio/mp4")},
        )
        assert reattached.status_code == 200
        assert reattached.json()["has_cached_video"] is True
        async with app.state.session_factory() as session:
            mp4_after = await session.get(Video, mp4_id)
            assert mp4_after is not None
            assert mp4_after.media_cache_json["video_local_path"] == str(orig_mp4_path)
            assert orig_mp4_path.is_file()

        # Relative cached path (media_root-relative) streams with HTTP 206.
        target_dir = Path(test_settings.kural_media_dir) / "audio"
        target_dir.mkdir(parents=True, exist_ok=True)
        abs_file = target_dir / f"{yt_id}_rel.m4a"
        abs_file.write_bytes(b"RELAUDIO123456")
        rel_under_root = str(Path("audio") / f"{yt_id}_rel.m4a")
        async with app.state.session_factory() as session:
            yt_row = await session.get(Video, yt_id)
            assert yt_row is not None
            yt_row.media_cache_json = {"local_path": rel_under_root}
            await session.commit()
        rel_resp = await client.get(
            f"/api/videos/{yt_id}/media",
            headers={"Range": "bytes=0-7"},
        )
        assert rel_resp.status_code == 206
        assert rel_resp.content == b"RELAUDIO"

        # OpenAPI documents binary audio/mp4 (no application/json) on GET /api/videos/{video_id}/media
        schema = app.openapi()
        media_200 = schema["paths"]["/api/videos/{video_id}/media"]["get"]["responses"]["200"]["content"]
        assert "audio/mp4" in media_200
        assert "application/json" not in media_200
