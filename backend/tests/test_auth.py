import threading
import time

import pytest
from authenticator import SoftwarePasskey
from conftest import OWNER, PASSWORD
from sqlalchemy import select, update

from lucid_api import cli_auth
from lucid_core.config import ConfigError
from lucid_core.db import read_session, write_session
from lucid_core.models import ApiToken, LoginSession, PasskeyChallenge, User


def login(client, password=PASSWORD, email=OWNER):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def code(reply):
    return reply.json()["detail"]["code"]


def test_fresh_database_bootstraps_the_owner_who_can_sign_in(anon):
    reply = login(anon, email=OWNER.upper())
    assert reply.status_code == 200
    assert reply.json()["user"]["email"] == OWNER
    cookie = reply.headers["set-cookie"]
    for flag in ("Secure", "HttpOnly", "SameSite=lax", "Path=/"):
        assert flag in cookie
    assert "domain" not in cookie.lower()
    assert anon.get("/api/auth/me").json()["csrf_token"] == reply.json()["csrf_token"]


def test_bootstrap_twice_keeps_one_owner_and_new_hash_signs_out(make_client, owner_env):
    from lucid_api.security import hash_password

    first = make_client(**owner_env)
    login(first)
    second = make_client(LUCID_ADMIN_PASSWORD_HASH=hash_password("another long passphrase"))
    with read_session() as session:
        assert len(session.scalars(select(User)).all()) == 1
        assert session.scalars(select(LoginSession)).all() == []
    assert login(second).status_code == 401
    assert login(second, "another long passphrase").status_code == 200


def test_session_and_token_secrets_are_not_stored(api):
    token = api.post("/api/auth/tokens", json={"name": "cli", "scopes": ["read"]}).json()["token"]
    with read_session() as session:
        saved = session.scalar(select(LoginSession)).token_hash
        assert saved != api.cookies["lucid_session"]
        assert token not in session.scalar(select(ApiToken)).token_hash


@pytest.mark.parametrize(
    "missing", ["LUCID_SESSION_SECRET", "LUCID_VAULT_KEY", "LUCID_ADMIN_EMAIL"]
)
def test_hosted_mode_refuses_to_start_without_its_settings(make_client, owner_env, missing):
    env = owner_env | {
        "LUCID_DEPLOYMENT_MODE": "hosted",
        "LUCID_WEBAUTHN_RP_ID": "lucid.example.test",
        "LUCID_PUBLIC_ORIGIN": "https://lucid.example.test",
    }
    assert make_client(**env).get("/api/health").status_code == 200
    with pytest.raises(ConfigError, match=missing):
        make_client(**{missing: ""})


def test_wrong_password_and_unknown_email_look_the_same(anon):
    wrong, unknown = login(anon, "nope"), login(anon, email="nobody@example.test")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_eleventh_attempt_in_the_window_is_limited(anon):
    assert [login(anon, "nope").status_code for _ in range(10)] == [401] * 10
    blocked = login(anon)
    assert (blocked.status_code, code(blocked)) == (429, "rate_limited")
    assert int(blocked.headers["retry-after"]) > 0
    assert login(anon, email="other@example.test").status_code == 401


def test_ip_rate_limit_stops_spraying_across_emails(anon):
    statuses = [login(anon, "nope", email=f"u{i}@example.test").status_code for i in range(40)]
    assert statuses == [401] * 40
    blocked = login(anon, "nope", email="fresh@example.test")
    assert (blocked.status_code, code(blocked)) == (429, "rate_limited")


def test_cookie_mutations_need_the_csrf_token_and_our_origin(api):
    body = {"name": "x", "scopes": ["read"]}
    token = api.headers.pop("X-CSRF-Token")
    assert api.get("/api/auth/tokens").status_code == 200
    assert code(api.post("/api/auth/tokens", json=body)) == "csrf"
    assert code(api.post("/api/auth/tokens", json=body, headers={"X-CSRF-Token": "bad"})) == "csrf"
    evil = {"X-CSRF-Token": token, "Origin": "https://evil.test"}
    assert code(api.post("/api/auth/tokens", json=body, headers=evil)) == "csrf"
    assert (
        api.post("/api/auth/tokens", json=body, headers={"X-CSRF-Token": token}).status_code == 201
    )


def test_login_from_another_site_is_refused(anon):
    reply = anon.post(
        "/api/auth/login",
        json={"email": OWNER, "password": PASSWORD},
        headers={"Origin": "https://evil.test"},
    )
    assert reply.status_code == 403


def test_logout_and_expiry_end_the_session(api):
    with write_session() as session:
        session.execute(update(LoginSession).values(expires_at=int(time.time()) - 1))
    assert api.get("/api/auth/me").status_code == 401
    api.headers["X-CSRF-Token"] = login(api).json()["csrf_token"]
    cookie = api.cookies["lucid_session"]
    assert api.post("/api/auth/logout").status_code == 204
    api.cookies.set("lucid_session", cookie)
    assert api.get("/api/auth/me").status_code == 401


def test_personal_tokens_are_scoped_expiring_and_revocable(api):
    made = api.post("/api/auth/tokens", json={"name": "cli", "scopes": ["read"]}).json()
    api.cookies.clear()
    api.headers.pop("X-CSRF-Token")
    bearer = {"Authorization": f"Bearer {made['token']}"}
    assert api.get("/api/videos", headers=bearer).status_code == 200
    denied = api.post("/api/videos/estimate", json={"url": "x"}, headers=bearer)
    assert (denied.status_code, code(denied)) == (403, "missing_scope")
    # A token can never manage the account itself, whatever its scopes.
    assert api.get("/api/auth/tokens", headers=bearer).status_code == 403

    with write_session() as session:
        session.execute(update(ApiToken).values(expires_at=int(time.time()) - 1))
    assert api.get("/api/videos", headers=bearer).status_code == 401
    with write_session() as session:
        session.execute(update(ApiToken).values(expires_at=int(time.time()) + 60))
    assert api.get("/api/videos", headers=bearer).status_code == 200

    api.headers["X-CSRF-Token"] = login(api).json()["csrf_token"]
    assert api.delete(f"/api/auth/tokens/{made['id']}").status_code == 204
    api.cookies.clear()
    assert api.get("/api/videos", headers=bearer).status_code == 401


def add_passkey(api, passkey):
    options = api.post("/api/auth/passkey/register/options").json()
    body = {
        "challenge_id": options["challenge_id"],
        "credential": passkey.register(options["public_key"]),
        "label": "Laptop",
    }
    return body, api.post("/api/auth/passkey/register/verify", json=body)


def test_passkey_register_then_sign_in_and_no_replay(api):
    passkey = SoftwarePasskey()
    body, reply = add_passkey(api, passkey)
    assert reply.status_code == 201, reply.text
    assert code(api.post("/api/auth/passkey/register/verify", json=body)) == "challenge_used"

    api.cookies.clear()
    options = api.post("/api/auth/passkey/login/options").json()
    answer = {
        "challenge_id": options["challenge_id"],
        "credential": passkey.sign_in(options["public_key"]),
    }
    assert api.post("/api/auth/passkey/login/verify", json=answer).json()["user"]["email"] == OWNER
    api.cookies.clear()
    replay = api.post("/api/auth/passkey/login/verify", json=answer)
    assert (replay.status_code, code(replay)) == (400, "challenge_used")


def test_a_failed_signature_still_uses_up_the_challenge(api):
    passkey = SoftwarePasskey()
    add_passkey(api, passkey)
    options = api.post("/api/auth/passkey/login/options").json()
    good = passkey.sign_in(options["public_key"])
    wrong_site = SoftwarePasskey(origin="https://evil.test")
    wrong_site.key, wrong_site.credential_id = passkey.key, passkey.credential_id
    bad = wrong_site.sign_in(options["public_key"])
    send = lambda c: api.post(  # noqa: E731
        "/api/auth/passkey/login/verify",
        json={"challenge_id": options["challenge_id"], "credential": c},
    )
    assert code(send(bad)) == "passkey_rejected"
    assert code(send(good)) == "challenge_used"


def test_expired_challenge_is_refused(api):
    passkey = SoftwarePasskey()
    add_passkey(api, passkey)
    options = api.post("/api/auth/passkey/login/options").json()
    with write_session() as session:
        session.execute(update(PasskeyChallenge).values(expires_at=int(time.time()) - 1))
    answer = {
        "challenge_id": options["challenge_id"],
        "credential": passkey.sign_in(options["public_key"]),
    }
    assert code(api.post("/api/auth/passkey/login/verify", json=answer)) == "challenge_used"


def test_two_uses_at_once_consume_a_challenge_once(api):
    from lucid_api.routers.auth import consume_challenge

    options = api.post("/api/auth/passkey/login/options").json()
    barrier, results = threading.Barrier(2), []

    def use():
        barrier.wait()
        try:
            consume_challenge(options["challenge_id"], "login", None)
            results.append(True)
        except Exception:
            results.append(False)

    threads = [threading.Thread(target=use) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == [False, True]


def test_hash_command_rejects_short_passwords_and_prints_argon2id(monkeypatch, capsys):
    monkeypatch.setattr(cli_auth, "getpass", lambda _prompt: "short")
    with pytest.raises(SystemExit):
        cli_auth.main()
    monkeypatch.setattr(cli_auth, "getpass", lambda _prompt: "a long passphrase")
    cli_auth.main()
    assert "$argon2id$" in capsys.readouterr().out


def test_session_answers_null_when_signed_out(anon):
    reply = anon.get("/api/auth/session")
    assert (reply.status_code, reply.json()) == (200, None)
    csrf = login(anon).json()["csrf_token"]
    signed_in = anon.get("/api/auth/session").json()
    assert (signed_in["user"]["email"], signed_in["csrf_token"]) == (OWNER, csrf)
