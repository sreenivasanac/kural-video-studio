"""The podcast feed as a podcast app sees it: no cookies, only the address."""

import logging
import os
import socket
import subprocess
import sys
from xml.etree import ElementTree as ET

import pytest
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from paced import add_file, add_video, owner

from lucid_core import cache, db, media, rss
from lucid_core.db import write_session
from lucid_core.models import User
from lucid_core.rss import HideTokens

ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
BODY = bytes(range(256)) * 4


@pytest.fixture
def app_client(api):
    """A podcast app: the same server, none of the cookies."""
    return TestClient(api.app, base_url="https://testserver")


def path_of(api):
    return api.get("/api/rss").json()["feed_url"].removeprefix("http://localhost:8085")


def items(reply):
    return ET.fromstring(reply.content).findall("channel/item")


def test_the_feed_lists_pinned_episodes_without_a_cookie(api, app_client):
    talk = add_video("Verse 11 & <பாசுரம்>", channel="Dushyanth")
    pinned = add_file(talk, "car_m4a", "rendered", pinned=True)
    add_file(add_video("b"), "car_m4a", "rendered", pinned=False)
    add_file(add_video("c"), "paced_mp4", "rendered")
    reply = app_client.get(path_of(api))
    assert reply.status_code == 200
    assert reply.headers["content-type"].startswith("application/rss+xml")
    assert reply.headers["cache-control"] == "private, no-store"
    root = ET.fromstring(reply.content)
    assert root.get("version") == "2.0" and root.findtext(f"channel/{ITUNES}block") == "Yes"
    [item] = items(reply)
    assert root.find(f"channel/{ITUNES}category").get("text") == "Education"
    assert item.findtext("title") == "Verse 11 & <பாசுரம்>"
    assert item.findtext(f"{ITUNES}duration") == "80"
    enclosure = item.find("enclosure")
    assert enclosure.get("type") == "audio/mp4" and enclosure.get("length") == "1024"
    assert enclosure.get("url").endswith(f"/media/{pinned}.m4a")
    audio = app_client.get(enclosure.get("url").removeprefix("http://localhost:8085"))
    assert (audio.status_code, audio.content) == (200, BODY)


@pytest.fixture
def episode(api):
    made = add_file(add_video(), "car_m4a", "rendered", pinned=True)
    return path_of(api).removesuffix(".xml") + f"/media/{made}.m4a", made


@pytest.mark.parametrize(
    ("asked", "status", "body", "content_range"),
    [("bytes=10-19", 206, BODY[10:20], "bytes 10-19/1024"),
     ("bytes=1000-", 206, BODY[1000:], "bytes 1000-1023/1024"),
     ("bytes=-5", 206, BODY[-5:], "bytes 1019-1023/1024"),
     ("bytes=1024-", 416, None, "bytes */1024")],
)  # fmt: skip
def test_an_episode_can_be_read_in_parts(app_client, episode, asked, status, body, content_range):
    reply = app_client.get(episode[0], headers={"Range": asked})
    assert reply.status_code == status
    assert reply.headers["content-range"].removeprefix("bytes ") == content_range.removeprefix(
        "bytes "
    )
    if body is not None:
        assert reply.content == body
        assert reply.headers["cache-control"] == "private, no-store"


def test_the_feed_itself_can_be_read_in_parts(api, app_client, episode):
    """Apple's check of a feed asks for the first bytes and wants a 206."""
    path = path_of(api)
    whole = app_client.get(path).content
    size = len(whole)
    for asked, body, first in (
        ("bytes=0-1", whole[:2], 0),
        ("bytes=10-", whole[10:], 10),
        ("bytes=-5", whole[-5:], size - 5),
        ("bytes=5-999999", whole[5:], 5),
    ):
        reply = app_client.get(path, headers={"Range": asked})
        assert (reply.status_code, reply.content) == (206, body)
        assert reply.headers["content-range"] == f"bytes {first}-{first + len(body) - 1}/{size}"
        assert reply.headers["content-type"].startswith("application/rss+xml")
    for asked in (f"bytes={size}-", "bytes=-0"):
        reply = app_client.get(path, headers={"Range": asked})
        assert (reply.status_code, reply.headers["content-range"]) == (416, f"bytes */{size}")
    for headers in ({"Range": "lines=1-2"}, {"Range": "bytes=0-1", "If-Range": '"old"'}):
        reply = app_client.get(path, headers=headers)
        assert (reply.status_code, reply.content) == (200, whole)


def test_head_says_how_long_an_episode_is(app_client, episode):
    reply = app_client.head(episode[0])
    assert (reply.status_code, reply.content) == (200, b"")
    assert reply.headers["content-length"] == "1024" and reply.headers["accept-ranges"] == "bytes"
    assert app_client.head(episode[0].split("/media/")[0] + ".xml").status_code == 200


def test_a_new_link_ends_the_old_feed_and_its_episodes(api, app_client, episode):
    old = path_of(api)
    fresh = api.post("/api/rss/rotate").json()
    assert fresh["rotated_at"] and not fresh["feed_url"].endswith(old)
    for path in (old, episode[0]):
        gone = app_client.get(path)
        assert gone.status_code == 404
        assert "text/html" not in gone.headers["content-type"]
    assert app_client.get(path_of(api)).status_code == 200


def test_unpinning_takes_an_episode_out_and_purging_removes_it(api, app_client, episode):
    api.patch(f"/api/artifacts/{episode[1]}", json={"pinned": False})
    assert items(app_client.get(path_of(api))) == []
    assert app_client.get(episode[0]).status_code == 404
    api.patch(f"/api/artifacts/{episode[1]}", json={"pinned": True})
    cache.purge(owner())
    assert len(items(app_client.get(path_of(api)))) == 1


def test_one_persons_token_never_opens_anothers_episode(api, app_client):
    with write_session() as session:
        stranger = User(email="other@example.test", password_hash="x")
        session.add(stranger)
        session.flush()
        user_id = stranger.id
    theirs = add_file(add_video("x", user_id=user_id), "car_m4a", "rendered", pinned=True)
    base = path_of(api).removesuffix(".xml")
    assert app_client.get(f"{base}/media/{theirs}.m4a").status_code == 404
    assert api.patch(f"/api/artifacts/{theirs}", json={"pinned": False}).status_code == 404
    assert api.get(f"/api/artifacts/{theirs}/time-map").status_code == 404
    source = add_file(add_video("mine"), "video", "upload")
    assert app_client.get(f"{base}/media/{source}.m4a").status_code == 404


def test_the_rest_of_the_app_still_needs_a_session(app_client):
    for path in ("/api/rss", "/api/car/episodes", "/api/settings/storage", "/api/presets"):
        assert app_client.get(path).status_code == 401
    assert app_client.post("/api/rss/rotate").status_code in (401, 403)
    assert app_client.get("/rss/nonsense").status_code == 404


def test_read_only_pat_cannot_mint_or_read_feed_url(api, app_client):
    from lucid_core.models import RssFeed

    token = api.post("/api/auth/tokens", json={"name": "reader", "scopes": ["read"]}).json()["token"]
    reply = app_client.get("/api/rss", headers={"Authorization": f"Bearer {token}"})
    assert reply.status_code == 403
    assert reply.json()["detail"]["code"] == "session_required"
    with db.read_session() as session:
        assert session.query(RssFeed).count() == 0


def test_ensure_feed_does_not_overwrite_existing_token(api, monkeypatch):
    from lucid_core.models import RssFeed

    first = path_of(api)
    original_get = db.read_session

    # Simulate a second caller that saw no row before the first caller committed.
    class EmptyRead:
        def __enter__(self):
            class Fake:
                def get(self, *_args):
                    return None

            return Fake()

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(rss, "read_session", lambda: EmptyRead())
    rss.ensure_feed(owner())
    monkeypatch.setattr(rss, "read_session", original_get)
    assert path_of(api) == first
    with db.read_session() as session:
        assert session.query(RssFeed).count() == 1


def test_without_a_vault_key_the_feed_says_what_to_do(api):
    media.get_settings().vault_key = ""
    assert api.get("/api/rss").json() == {
        "available": False, "reason": "Set LUCID_VAULT_KEY to turn on your Private Podcast RSS feed.",
        "feed_url": None, "episode_count": 0, "rotated_at": None,
    }  # fmt: skip
    assert api.post("/api/rss/rotate").status_code == 503


def test_the_token_is_not_stored_readable(api, settings):
    token = path_of(api).removeprefix("/rss/").removesuffix(".xml")
    for file in settings.db_path.parent.glob("lucid.db*"):
        assert token.encode() not in file.read_bytes()


@given(st.from_regex(r"[A-Za-z0-9_-]{43}", fullmatch=True),
       st.sampled_from([".xml", "/media/abc.m4a", "", "/", ".xml?x=1", "/x/y"]))  # fmt: skip
def test_no_shape_of_address_gets_a_token_into_the_log(token, rest):
    record = logging.LogRecord(
        "uvicorn.access", 20, "", 0, '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", f"/rss/{token}{rest}", "1.1", 200), None,
    )  # fmt: skip
    HideTokens().filter(record)
    assert token not in record.getMessage() and "/rss/<token>" in record.getMessage()


def test_a_real_server_never_prints_the_token(settings, tmp_path):
    """The whole path: uvicorn's own access log on stdout and stderr, asked by curl."""
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    db.migrate()
    with write_session() as session:
        person = User(email="owner@example.test", password_hash="x")
        session.add(person)
        session.flush()
        user_id = person.id
    token = rss.link(user_id).rsplit("/", 1)[1].removesuffix(".xml")
    log = tmp_path / "server.log"
    with log.open("wb") as out:
        server = subprocess.Popen(
            [sys.executable, "-m", "lucid_api.main"], stdout=out, stderr=out,
            env={**os.environ, "LUCID_BIND_PORT": str(port)},
        )  # fmt: skip
        try:
            base = f"http://127.0.0.1:{port}"
            curl = ["curl", "-s", "-o", os.devnull, "-w", "%{http_code} "]
            subprocess.run([*curl, "--retry", "30", "--retry-connrefused", "--retry-delay", "1",
                            f"{base}/api/health"], check=True, capture_output=True)  # fmt: skip
            asked = [
                f"{base}/rss/{token}.xml",
                f"{base}/rss/{token}/media/x.m4a",
                f"{base}/rss/{token}",
            ]
            codes = [subprocess.check_output([*curl, url], text=True).strip() for url in asked]
        finally:
            server.terminate()
            server.wait(10)
    text = log.read_text()
    assert codes == ["200", "404", "404"]
    assert text.count("/rss/<token>") == 3 and token not in text
