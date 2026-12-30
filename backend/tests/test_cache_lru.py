"""What makes way for new files, and what never does."""

import shutil

import pytest
from paced import add_file, add_video, on_disk

from lucid_core import cache, jobs, media, renders
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError
from lucid_core.models import Job, MediaArtifact, User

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


def reserved(kind="pace_mp4") -> tuple[int, int]:
    with read_session() as session:
        job = session.query(Job).filter_by(kind=kind).one()
        return job.reserved_keep_bytes, job.reserved_disk_bytes


def test_a_two_hour_render_reserves_the_download_the_result_and_the_scratch(disk, api):
    media.get_settings().media_cache_max_gb = 40
    renders.start(add_video(duration_sec=7200), "pace_mp4")
    # 7200 s of source at 200 KB/s, and 7200 s of result at 140 KB/s: nobody has listened yet, and
    # music would keep its speed. The pictures wait on the disk once more before they are joined.
    assert reserved() == (1_440_000_000 + 1_008_000_000, 1_440_000_000 + 2 * 1_008_000_000)


def test_a_part_of_a_talk_reserves_only_that_part(disk, api):
    talk = add_video(silence_map={"pauses": [], "protected": [], "source": "vad"})
    add_file(talk, "video", "upload")  # 80 s
    chapter = {"chapter_start_sec": 10, "chapter_end_sec": 60, "speech_speed": 1.25}
    api.post(f"/api/videos/{talk}/pace/render", json={"kind": "pace_mp4", "overrides": chapter})
    keep, work = reserved()
    assert keep == pytest.approx(40 * 140_000, rel=0.01) and work == 2 * keep


def test_a_talk_of_unknown_length_reserves_the_largest_download(disk, api):
    media.get_settings().media_cache_max_gb = 40
    renders.start(add_video(duration_sec=0), "pace_mp4")
    largest = media.get_settings().render_source_max_mb * 1024**2
    assert reserved() == (largest, 2 * largest)


def test_two_renders_cannot_both_be_promised_the_last_space(disk, api):
    talks = [add_video(name, duration_sec=20) for name in "ab"]
    for talk in talks:
        add_file(talk, "audio", "upload", size=1000)
    renders.start(talks[0], "car_m4a")
    keep, _ = reserved("car_m4a")
    media.get_settings().media_cache_max_gb = (2000 + 1.5 * keep) / GB
    with pytest.raises(LucidError) as error:
        renders.start(talks[1], "car_m4a")
    assert error.value.code == "storage_full"
    with write_session() as session:  # the first is over, and so is its claim
        job = session.query(Job).one()
        jobs._finish(session, job, "failed", "x", "x")
    renders.start(talks[1], "car_m4a")


def test_a_running_render_stops_when_the_disk_fills_up(disk, monkeypatch):
    class Context:
        def check_stopping(self): ...
        def progress(self, *_): ...

    tick = renders.Progress(Context()).step("Rendering", 0, 100)
    tick(0.1)
    disk.free = GB
    monkeypatch.setattr(renders.time, "monotonic", lambda now=renders.time.monotonic(): now + 5)
    with pytest.raises(LucidError) as error:
        tick(0.2)
    assert error.value.code == "storage_full"


def test_a_render_that_outgrew_its_estimate_is_not_kept_below_the_floor(
    api, clips, work, monkeypatch
):
    """The disk had room for the estimate. Nothing checks in between here, only the last look."""
    video = add_video(duration_sec=6)
    with write_session() as session:
        user = session.query(User).one().id
        copy = media.get_settings().media_dir.parent / "copy.mp4"
        shutil.copy(clips["video"], copy)
        media.store_artifact(session, user, video, copy)
    settings, root = media.get_settings(), media.get_settings().media_dir
    settings.disk_free_floor_gb = 2
    held = lambda: sum(f.stat().st_size for f in root.rglob("*") if f.is_file())  # noqa: E731
    before = held()
    room_for = 100_000
    monkeypatch.setattr(cache, "_free", lambda: 2 * GB + room_for - (held() - before))
    monkeypatch.setattr(renders, "MADE_VIDEO", 1000)
    monkeypatch.setattr(cache, "check_floor", lambda: None)

    def big(_path, _segments, _folder, out, _tick):
        out.write_bytes(bytes(room_for + 1))

    monkeypatch.setattr(renders, "render_mp4", big)
    renders.start(video, "pace_mp4")
    work()
    with read_session() as session:
        job = session.query(Job).one()
        assert (job.status, job.error_code) == ("failed", "storage_full")
        assert session.query(MediaArtifact).count() == 1
    assert held() == before

    # Scratch beside the finished file is on its way out, so it doesn't count.
    def beside(_path, _segments, folder, out, _tick):
        (folder / "piece").write_bytes(bytes(room_for - 1000))
        out.write_bytes(bytes(room_for - 1000))

    monkeypatch.setattr(renders, "render_mp4", beside)
    renders.start(video, "pace_mp4")
    work()
    assert api.get(f"/api/videos/{video}").json()["paced_mp4"]


def test_purge_and_the_list_of_files_leave_other_people_alone(disk, api):
    mine = add_file(add_video("mine"), "car_m4a", "rendered", size=100)
    with write_session() as session:
        stranger = User(email="other@example.test", password_hash="x")
        session.add(stranger)
        session.flush()
        user_id = stranger.id
    theirs = add_file(add_video("x", user_id=user_id), "car_m4a", "rendered", size=500)
    pinned = add_file(add_video("y", user_id=user_id), "car_m4a", "rendered", size=70, pinned=True)
    before = api.get("/api/settings/storage").json()
    assert (before["used_bytes"], before["evictable_bytes"], before["artifact_count"]) == (
        670,
        100,
        1,
    )
    assert (before["pinned"], before["pinned_bytes"]) == ([], 0)
    api.post("/api/settings/storage/purge")
    assert (on_disk(theirs), on_disk(pinned), on_disk(mine)) == (True, True, False)
