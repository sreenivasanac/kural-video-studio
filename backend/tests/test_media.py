import hashlib
import math

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import select
from world import fake_downloads, open_world

from lucid_core import media
from lucid_core.db import read_session, write_session
from lucid_core.models import Job, MediaArtifact, UploadSession, User, Video


@pytest.fixture
def studio(keys, web, clips, monkeypatch, request):
    open_world(web)
    fake_downloads(monkeypatch, clips)
    return request.getfixturevalue("api")


def code(reply):
    return reply.json()["detail"]["code"]


@pytest.fixture
def artifact(api, clips, tmp_path):
    import shutil

    copy = shutil.copy(clips["video"], tmp_path / "copy.mp4")
    user_id = api.get("/api/auth/me").json()["user"]["id"]
    with write_session() as session:
        video = Video(user_id=user_id, platform="upload", source_id="1", title="t")
        session.add(video)
        session.flush()
        row = media.store_artifact(session, user_id, video.id, tmp_path / "copy.mp4")
    assert copy
    return row


# Streaming --------------------------------------------------------------------------------------


def test_stream_supports_what_a_video_element_asks_for(api, artifact, clips):
    whole = clips["video"].read_bytes()
    url, size = f"/api/artifacts/{artifact.id}/stream", len(whole)
    full = api.get(url)
    assert (full.status_code, full.content) == (200, whole)
    assert full.headers["accept-ranges"] == "bytes"
    assert full.headers["content-type"] == "video/mp4"

    middle = api.get(url, headers={"Range": "bytes=100-199"})
    assert (middle.status_code, middle.content) == (206, whole[100:200])
    assert middle.headers["content-range"] == f"bytes 100-199/{size}"
    assert api.get(url, headers={"Range": "bytes=-50"}).content == whole[-50:]
    assert api.get(url, headers={"Range": f"bytes={size - 5}-"}).content == whole[-5:]

    beyond = api.get(url, headers={"Range": f"bytes={size}-"})
    assert beyond.status_code == 416

    head = api.head(url)
    assert (head.status_code, head.content, head.headers["content-length"]) == (200, b"", str(size))


def test_stream_is_private_to_its_owner(api, artifact):
    with write_session() as session:
        other = User(email="other@example.test", password_hash="x")
        session.add(other)
        session.flush()
        session.get(MediaArtifact, artifact.id).user_id = other.id
    assert api.get(f"/api/artifacts/{artifact.id}/stream").status_code == 404
    api.cookies.clear()
    assert api.get(f"/api/artifacts/{artifact.id}/stream").status_code == 401


@pytest.mark.parametrize("path", ["../lucid.db", "/etc/hosts"])
def test_stream_never_leaves_the_media_folder(api, artifact, path):
    with write_session() as session:
        session.get(MediaArtifact, artifact.id).file_path = path
    assert api.get(f"/api/artifacts/{artifact.id}/stream").status_code == 404


# Uploads ----------------------------------------------------------------------------------------


@pytest.fixture
def small_chunks(monkeypatch):
    from lucid_api.routers import media as route

    monkeypatch.setattr(route, "MB", 1024)  # 8 KB chunks, so a tiny file needs several


def begin(client, data, name="talk.mp4", **extra):
    return client.post("/api/uploads/init", json={"name": name, "size": len(data), **extra})


def pieces(upload, data):
    size = upload["chunk_size_bytes"]
    return [data[i * size : (i + 1) * size] for i in range(math.ceil(len(data) / size))]


def test_interrupted_upload_resumes_and_matches(studio, clips, work, small_chunks):
    data = clips["video"].read_bytes()
    upload = begin(studio, data, sha256=hashlib.sha256(data).hexdigest()).json()
    url, parts = f"/api/uploads/{upload['upload_id']}", pieces(upload, data)
    assert len(parts) > 3
    for n in (0, 2):
        studio.put(f"{url}/chunk/{n}", content=parts[n])
    assert code(studio.post(f"{url}/complete", json={})) == "incomplete"

    status = studio.get(url).json()  # what a reloaded page asks first
    assert status["received_chunks"] == [0, 2]
    assert status["received_bytes"] == len(parts[0]) + len(parts[2])
    for n in range(len(parts)):
        if n not in status["received_chunks"]:
            studio.put(f"{url}/chunk/{n}", content=parts[n])
    studio.put(f"{url}/chunk/1", content=parts[1])  # sending one twice is harmless

    done = studio.post(f"{url}/complete", json={})
    assert done.status_code == 202, done.text
    video = studio.get(f"/api/videos/{done.json()['video_id']}").json()
    assert (video["title"], video["artifact"]["kind"], video["duration_sec"]) == (
        "talk",
        "video",
        6,
    )
    with read_session() as session:
        row = session.scalar(select(MediaArtifact))
        assert row.sha256 == hashlib.sha256(data).hexdigest()
        assert media.artifact_path(row).read_bytes() == data
        assert "talk" not in row.file_path
    assert not (media.get_settings().media_dir / "staging" / upload["upload_id"]).exists()
    work()
    assert studio.get(f"/api/videos/{done.json()['video_id']}").json()["status"] == "ready"


def test_bad_chunks_are_refused(studio, clips, small_chunks):
    data = clips["video"].read_bytes()
    upload = begin(studio, data).json()
    url, first = f"/api/uploads/{upload['upload_id']}/chunk", pieces(upload, data)[0]
    assert studio.put(f"{url}/0", content=first + b"x").status_code == 413
    assert studio.put(f"{url}/0", content=first[:-1]).status_code == 422
    assert studio.put(f"{url}/999", content=first).status_code == 409
    assert (
        studio.put(f"{url}/0", content=first, headers={"X-Chunk-SHA256": "0" * 64}).status_code
        == 422
    )
    assert studio.get(f"/api/uploads/{upload['upload_id']}").json()["received_chunks"] == []


@pytest.mark.parametrize(
    ("name", "expected"), [("fake", "bad_media"), ("mute", "no_audio"), ("playlist", "bad_media")]
)
def test_files_that_are_not_playable_talks_are_refused(studio, clips, name, expected):
    data = {
        "fake": b"MZ not a video" * 100,
        "mute": clips["mute"].read_bytes(),
        # A playlist could make ffmpeg fetch other addresses.
        "playlist": b"#EXTM3U\n#EXTINF:1,\nhttp://169.254.169.254/x.ts\n#EXT-X-ENDLIST\n",
    }[name]
    upload = begin(studio, data).json()
    studio.put(f"/api/uploads/{upload['upload_id']}/chunk/0", content=data)
    reply = studio.post(f"/api/uploads/{upload['upload_id']}/complete", json={})
    assert (reply.status_code, code(reply)) == (422, expected)
    assert studio.get("/api/videos").json() == []


def test_wrong_checksum_is_refused(studio, clips):
    data = clips["talk"].read_bytes()
    upload = begin(studio, data, sha256="0" * 64).json()
    studio.put(f"/api/uploads/{upload['upload_id']}/chunk/0", content=data)
    assert (
        code(studio.post(f"/api/uploads/{upload['upload_id']}/complete", json={})) == "bad_checksum"
    )


def test_size_limit_and_disk_floor(studio, monkeypatch):
    big = studio.post("/api/uploads/init", json={"name": "a.mp4", "size": 501 * 1024**2})
    assert (big.status_code, code(big)) == (413, "too_large")
    media.get_settings().disk_free_floor_gb = 2

    class Usage:
        free = 2 * 1024**3 + 100

    monkeypatch.setattr(media.shutil, "disk_usage", lambda _path: Usage)
    assert studio.post("/api/uploads/init", json={"name": "a.mp4", "size": 50}).status_code == 201
    full = studio.post("/api/uploads/init", json={"name": "a.mp4", "size": 51})
    assert (full.status_code, code(full)) == (507, "disk_full")


def test_uploads_in_progress_hold_their_space(studio, monkeypatch):
    """Free space only covers the first upload's parts and joined file."""
    media.get_settings().disk_free_floor_gb = 2
    folder = media.get_settings().media_dir
    room = [100]

    class Usage:
        @property
        def free(self):
            stored = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
            return 2 * 1024**3 + room[0] - stored

    monkeypatch.setattr(media.shutil, "disk_usage", lambda _path: Usage())
    begin_one = lambda: studio.post(  # noqa: E731
        "/api/uploads/init", json={"name": "a.mp4", "size": 50}
    )
    first = begin_one()
    assert first.status_code == 201
    assert code(begin_one()) == "disk_full"
    url = f"/api/uploads/{first.json()['upload_id']}"
    assert studio.put(f"{url}/chunk/0", content=b"x" * 50).status_code == 200
    assert code(begin_one()) == "disk_full"  # the joined file still needs its half
    room[0] = 99  # something else on the server used the space
    assert code(studio.post(f"{url}/complete", json={})) == "disk_full"
    assert studio.get(url).json()["status"] == "open"
    room[0] = 40
    assert code(studio.put(f"{url}/chunk/0", content=b"x" * 50)) == "disk_full"
    studio.delete(url)
    room[0] = 100
    assert begin_one().status_code == 201


def test_upload_that_was_finishing_when_the_server_died_can_be_finished(
    studio, clips, make_client, owner_env
):
    data = clips["talk"].read_bytes()
    upload = begin(studio, data).json()
    url = f"/api/uploads/{upload['upload_id']}"
    studio.put(f"{url}/chunk/0", content=data)
    with write_session() as session:
        session.scalar(select(UploadSession)).status = "completing"
    assert code(studio.post(f"{url}/complete", json={})) == "busy"
    make_client(**owner_env)  # the server starts again
    assert studio.post(f"{url}/complete", json={}).status_code == 202


@pytest.mark.parametrize(
    ("engine", "first"), [("sarvam", ["sarvam"]), (None, ["gemini-audio", "sarvam"])]
)
def test_upload_uses_the_source_the_person_picked(studio, clips, engine, first):
    data = clips["talk"].read_bytes()
    upload = begin(studio, data).json()
    studio.put(f"/api/uploads/{upload['upload_id']}/chunk/0", content=data)
    body = {"engine": engine} if engine else {}
    done = studio.post(f"/api/uploads/{upload['upload_id']}/complete", json=body).json()
    with read_session() as session:
        assert session.get(Job, done["job_id"]).params["engines"] == first


def test_abandoned_uploads_are_cleaned(studio, clips):
    from lucid_core import pipeline

    data = clips["talk"].read_bytes()
    upload = begin(studio, data).json()
    folder = pipeline.upload_folder(upload["upload_id"])
    studio.put(f"/api/uploads/{upload['upload_id']}/chunk/0", content=data)
    pipeline.prune()
    assert folder.exists()
    with write_session() as session:
        session.scalar(select(UploadSession)).expires_at = 1
    pipeline.prune()
    assert not folder.exists()
    second = begin(studio, data).json()
    assert studio.delete(f"/api/uploads/{second['upload_id']}").status_code == 204
    assert not pipeline.upload_folder(second["upload_id"]).exists()


def test_uploaded_file_can_rescue_a_video_lucid_could_not_fetch(studio, clips, work):
    made = studio.post(
        "/api/videos/ingest", json={"url": "https://x.com/pranvtwt/status/2128098883616075968"}
    ).json()
    data = clips["video"].read_bytes()
    upload = begin(studio, data, video_id=made["video_id"]).json()
    studio.put(f"/api/uploads/{upload['upload_id']}/chunk/0", content=data)
    done = studio.post(f"/api/uploads/{upload['upload_id']}/complete", json={}).json()
    assert done["video_id"] == made["video_id"]
    work()
    video = studio.get(f"/api/videos/{made['video_id']}").json()
    assert (video["status"], video["platform"], video["artifact"]["kind"]) == (
        "ready",
        "x",
        "video",
    )


# Waveform ---------------------------------------------------------------------------------------


def test_waveform_marks_the_silent_stretch():
    talk = [1000] * 700 + [2] * 140 + [1000] * 560  # 35 s of sound, 7 s of silence, 28 s of sound
    bars = media.bars_from_peaks(talk)["bars"]
    paused = [n for n, bar in enumerate(bars) if bar["pause"]]
    assert paused == list(range(70, 84))
    assert all(bars[n]["level"] == 0 for n in paused) and bars[0]["level"] == 9


@given(st.lists(st.integers(0, 32767), min_size=1, max_size=2000))
def test_waveform_always_has_140_bars_in_range(peaks):
    bars = media.bars_from_peaks(peaks)["bars"]
    assert len(bars) == 140
    assert all(0 <= bar["level"] <= 9 for bar in bars)


def test_short_breaths_in_an_hour_long_talk_are_not_drawn_as_pauses():
    # One bar covers 25 s here. A 1 s breath every 10 s must not turn nonstop talk into a pause.
    talk = ([1000] * 180 + [2] * 20) * 350
    assert not any(bar["pause"] for bar in media.bars_from_peaks(talk)["bars"])


def test_prepare_artifact_moves_before_db_and_caller_can_clean_up(api, clips, tmp_path):
    import shutil

    copy = tmp_path / "outside.mp4"
    shutil.copy(clips["video"], copy)
    staged = media.prepare_artifact(copy)
    assert not copy.exists() and staged.target.exists()
    staged.target.unlink()
    assert not staged.target.exists()


def test_worker_continues_claiming_when_maintenance_fails(monkeypatch):
    from lucid_worker import __main__ as worker

    claimed = []

    def boom():
        raise RuntimeError("bad oembed")

    class OneShot:
        def __init__(self):
            self.stopped = False

        def is_set(self):
            return self.stopped

        def set(self):
            self.stopped = True

        def wait(self, _):
            self.stopped = True

    monkeypatch.setattr(worker, "migrate", lambda: None)
    monkeypatch.setattr(type(worker.get_settings()), "validate_startup", lambda _self: None)
    monkeypatch.setattr(worker.jobs, "heartbeat", lambda *_: None)
    monkeypatch.setattr(worker.budget, "settle_abandoned", lambda: None)
    monkeypatch.setattr(worker.pipeline, "prune", boom)
    monkeypatch.setattr(worker, "work_once", lambda wid: (claimed.append(wid), False)[1])
    monkeypatch.setattr(worker.threading, "Event", OneShot)
    worker.main()
    assert len(claimed) == 1
