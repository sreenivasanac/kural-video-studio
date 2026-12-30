"""What makes way for new files, and what never does."""

import pytest
from paced import add_file, add_video, on_disk

from lucid_core import cache, media, renders
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError
from lucid_core.models import Job, MediaArtifact

GB = 1024**3


@pytest.fixture
def disk(api, monkeypatch):
    """A disk with 100 GB free unless a test says otherwise."""

    class Usage:
        free = 100 * GB

    monkeypatch.setattr(media.shutil, "disk_usage", lambda _path: Usage)
    media.get_settings().disk_free_floor_gb = 2
    return Usage


def room(keep: int, work: int = 0) -> None:
    with write_session() as session:
        files = cache.make_room(session, keep, work)
    cache.delete_files(files)


def test_the_longest_unused_file_goes_first(disk):
    video = add_video()
    old = add_file(video, "paced_mp4", "rendered", used_at=10, size=GB)
    new = add_file(add_video("b"), "paced_mp4", "rendered", used_at=30, size=GB)
    middle = add_file(add_video("c"), "video", "fetched", used_at=20, size=GB)
    room(int(1.5 * GB))
    assert [on_disk(old), on_disk(middle), on_disk(new)] == [False, True, True]


def protected(kind):
    video = add_video(
        kind, **({"source_url": None, "platform": "upload"} if "upload" in kind else {})
    )
    if kind == "upload":
        return add_file(video, "video", "upload", size=4 * GB)
    if kind == "pinned episode":
        return add_file(video, "car_m4a", "rendered", size=4 * GB, pinned=True)
    if kind == "copy without a link":
        return add_file(add_video("lost", source_url=None), "video", "fetched", size=4 * GB)
    with write_session() as session:
        user = session.get_one(
            MediaArtifact, add := add_file(video, "video", "fetched", size=4 * GB)
        )
        session.add(Job(user_id=user.user_id, video_id=video, kind="pace_mp4", status="running"))
    return add


@pytest.mark.parametrize("kind", ["upload", "pinned episode", "file in use", "copy without a link"])
def test_some_files_are_never_deleted(disk, api, kind):
    """Not by a new render, a full disk, the daily clean-up or the Purge button."""
    kept = protected(kind)
    with pytest.raises(LucidError) as error:
        room(1000)
    assert (error.value.status, error.value.code) == (507, "storage_full")
    assert error.value.message == "Storage full. Unpin episodes or delete old uploads."
    disk.free = 0
    cache.evict_if_needed()
    assert api.post("/api/settings/storage/purge").status_code == 200
    assert on_disk(kept)


def test_nothing_is_deleted_when_there_is_still_no_room(disk):
    add_file(add_video(), "video", "upload", size=4 * GB)
    spare = add_file(add_video("b"), "paced_mp4", "rendered", size=100)
    with pytest.raises(LucidError):
        room(1000)
    assert on_disk(spare)


def test_the_free_space_floor_counts_work_already_promised(disk):
    video = add_video()
    disk.free = 3 * GB
    room(0, GB)
    with write_session() as session:
        session.add(
            Job(user_id=session.get_one(MediaArtifact, add_file(video, "audio", "upload")).user_id,
                video_id=video, kind="car_m4a", status="queued", reserved_disk_bytes=GB)
        )  # fmt: skip
    with pytest.raises(LucidError) as error:
        room(0, 1)
    assert error.value.code == "storage_full"


def test_a_render_is_refused_over_http_when_uploads_fill_the_cap(disk, api):
    add_file(add_video("big"), "video", "upload", size=4 * GB)
    talk = add_video("talk")
    reply = api.post(f"/api/videos/{talk}/pace/render", json={"kind": "car_m4a"})
    assert (reply.status_code, reply.json()["detail"]["code"]) == (507, "storage_full")
    with read_session() as session:
        assert session.query(Job).count() == 0


def test_purge_empties_only_the_cache_and_the_numbers_follow(disk, api):
    upload = add_file(add_video("u"), "video", "upload", size=2 * GB)
    pinned = add_file(add_video("p"), "car_m4a", "rendered", size=int(1.3 * GB), pinned=True)
    loose = add_file(add_video("l"), "car_m4a", "rendered", size=100)
    before = api.get("/api/settings/storage").json()
    assert (before["upload_bytes"], before["pinned_bytes"], before["evictable_bytes"]) == (
        2 * GB, int(1.3 * GB), 100,
    )  # fmt: skip
    assert before["used_bytes"] == 2 * GB + int(1.3 * GB) + 100 and before["max_bytes"] == 4 * GB
    assert before["pinned_warn"] is True  # 3.3 of 4 GB can't be cleared
    assert [e["title"] for e in before["pinned"]] == ["p"]
    after = api.post("/api/settings/storage/purge").json()
    assert (after["evictable_bytes"], after["used_bytes"]) == (0, before["used_bytes"] - 100)
    assert (on_disk(upload), on_disk(pinned), on_disk(loose)) == (True, True, False)


def test_playing_a_file_keeps_it_longer(disk, api):
    old = add_file(add_video("a"), "paced_mp4", "rendered", used_at=10, size=2 * GB)
    other = add_file(add_video("b"), "paced_mp4", "rendered", used_at=20, size=2 * GB)
    assert api.get(f"/api/artifacts/{old}/stream").status_code == 200
    room(100)
    assert (on_disk(old), on_disk(other)) == (True, False)


def test_an_upload_makes_the_cache_shrink_back_under_the_cap(disk, api):
    loose = add_file(add_video(), "paced_mp4", "rendered", size=5 * GB)
    api.post("/api/uploads/init", json={"name": "a.mp4", "size": 10})
    assert not on_disk(loose)


def test_a_two_hour_render_reserves_the_download_the_result_and_the_scratch(disk, api):
    talk = add_video(duration_sec=7200)
    renders.start(talk, "pace_mp4")
    with read_session() as session:
        reserved = session.query(Job).one().reserved_disk_bytes
    # 7200 s of source at 200 KB/s, then twice 5760 s of result at 140 KB/s.
    assert reserved == 1_440_000_000 + 2 * 806_400_000
