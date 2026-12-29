"""Shared fixtures. Tests never read the real .env and never touch the network."""

from __future__ import annotations

import base64
import os
import socket
from pathlib import Path

import pytest

os.environ["LUCID_ENV_FILE"] = "/nonexistent/.env"

from lucid_core import config, db
from lucid_core.config import PROVIDER_ENV


@pytest.fixture(autouse=True)
def _no_network(monkeypatch, request):
    """Any real socket connection fails the test, unless it is marked live."""
    if request.node.get_closest_marker("live"):
        return

    def refuse(self, address):
        raise AssertionError(f"Test tried to open a network connection to {address}")

    monkeypatch.setattr(socket.socket, "connect", refuse)


@pytest.fixture(autouse=True)
def settings(monkeypatch, tmp_path: Path):
    for name in PROVIDER_ENV.values():
        monkeypatch.delenv(name, raising=False)
    env = {
        "LUCID_DB_PATH": str(tmp_path / "lucid.db"),
        "LUCID_MEDIA_DIR": str(tmp_path / "media"),
        "LUCID_WEB_DIST_DIR": str(tmp_path / "dist"),
        "LUCID_SESSION_SECRET": "s" * 64,
        "LUCID_VAULT_KEY": base64.b64encode(b"k" * 32).decode(),
        "LUCID_DISK_FREE_FLOOR_GB": "0",
    }
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    config.get_settings.cache_clear()
    db.get_engine.cache_clear()
    yield config.get_settings()
    config.get_settings.cache_clear()
    db.get_engine.cache_clear()


@pytest.fixture
def database(settings):
    db.migrate()


@pytest.fixture
def user(database):
    from lucid_core.models import User

    with db.write_session() as session:
        row = User(email="owner@example.test", password_hash="x")
        session.add(row)
    return row


PASSWORD = "correct horse battery"
OWNER = "owner@example.test"


@pytest.fixture
def make_client(monkeypatch):
    """Start the real app (migrations and owner bootstrap included) with extra settings."""
    from contextlib import ExitStack

    from fastapi.testclient import TestClient

    stack = ExitStack()

    def start(**env: str) -> TestClient:
        from lucid_api.main import create_app

        for name, value in env.items():
            monkeypatch.setenv(name, value)
        config.get_settings.cache_clear()
        origin = config.get_settings().public_origin
        client = TestClient(create_app(), base_url="https://testserver", headers={"Origin": origin})
        return stack.enter_context(client)

    with stack:
        yield start


@pytest.fixture(scope="session")
def owner_env():
    from lucid_api.security import hash_password

    return {"LUCID_ADMIN_EMAIL": OWNER, "LUCID_ADMIN_PASSWORD_HASH": hash_password(PASSWORD)}


@pytest.fixture
def anon(make_client, owner_env):
    return make_client(**owner_env)


@pytest.fixture
def api(anon):
    """A signed-in client that sends the CSRF header."""
    reply = anon.post("/api/auth/login", json={"email": OWNER, "password": PASSWORD})
    assert reply.status_code == 200, reply.text
    anon.headers["X-CSRF-Token"] = reply.json()["csrf_token"]
    return anon


@pytest.fixture
def web(monkeypatch):
    """All of Lucid's outgoing HTTP goes to this fake."""
    import httpx
    from fakes import FakeWeb

    from lucid_core import http

    fake = FakeWeb()
    monkeypatch.setattr(http, "transport", httpx.MockTransport(fake))
    return fake


@pytest.fixture(scope="session")
def clips(tmp_path_factory) -> dict[str, Path]:
    """Real little media files: a 6 s MP4 with sound, a 6 s silent-video MP4 and a 40 s MP3."""
    import subprocess

    folder = tmp_path_factory.mktemp("clips")
    tone, picture = "sine=frequency=300:duration={}", "testsrc=size=160x90:rate=10:duration=6"
    make = {
        "video.mp4": ["-f", "lavfi", "-i", picture, "-f", "lavfi", "-i", tone.format(6), "-pix_fmt",
                      "yuv420p", "-c:v", "libx264", "-c:a", "aac", "-movflags", "+faststart"],
        "mute.mp4": ["-f", "lavfi", "-i", picture, "-pix_fmt", "yuv420p", "-c:v", "libx264"],
        "talk.mp3": ["-f", "lavfi", "-i", tone.format(40)],
    }  # fmt: skip
    for name, args in make.items():
        subprocess.run(["ffmpeg", "-v", "error", "-y", *args, str(folder / name)], check=True)
    return {Path(name).stem: folder / name for name in make}


@pytest.fixture
def keys(monkeypatch):
    """Server keys for every provider the pipeline uses."""
    for name in ("GEMINI_API_KEY", "SARVAM_API_KEY", "YOUTUBE_API_KEY"):
        monkeypatch.setenv(name, f"test-{name.lower()}")
    return monkeypatch


@pytest.fixture
def work():
    """Run the real worker step until the queue is empty."""
    from lucid_worker.__main__ import work_once

    def run(worker_id="worker-1"):
        while work_once(worker_id):
            pass

    return run
