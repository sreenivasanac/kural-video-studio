"""Real renders through the API and the worker, beside other work."""

import os
import shutil
import signal
import threading
import time

import pytest
from paced import add_file, add_transcript, add_video, owner
from world import YT_URL, fake_downloads, open_world

from lucid_core import cache, jobs, media, pipeline, renders, ytdlp
from lucid_core.db import read_session, write_session
from lucid_core.models import Job, MediaArtifact, UsageLedger, Video
from lucid_worker import __main__ as worker


@pytest.fixture
def studio(api, web, clips, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g" * 20)
    media.get_settings.cache_clear()
    open_world(web)
    fake_downloads(monkeypatch, clips, metadata={"title": "T", "duration": 40})
    return api


def uploaded(clip) -> str:
    """A ready talk with a real file."""
    video = add_video("Uploaded", platform="upload", source_url=None, duration_sec=6)
    copy = media.get_settings().media_dir / "copy.tmp"
    copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(clip, copy)
    with write_session() as session:
        media.store_artifact(session, owner(), video, copy, "upload")
    return video


def view(api, video):
    return api.get(f"/api/videos/{video}").json()


def job_of(api, video, kind):
    return next(j for j in view(api, video)["render_jobs"] if j["kind"] == kind)


@pytest.mark.parametrize("vault_key", [True, False])
def test_car_audio_and_faster_mp4_of_an_upload(studio, clips, work, vault_key):
    if not vault_key:
        media.get_settings().vault_key = ""
    video = uploaded(clips["video"])
    source = view(studio, video)["artifact"]["id"]
    for kind in ("car_m4a", "pace_mp4"):
        reply = studio.post(f"/api/videos/{video}/pace/render", json={"kind": kind})
        assert (reply.status_code, reply.json()["status"]) == (202, "queued")
    work()
    page = view(studio, video)
    assert [j["status"] for j in page["render_jobs"]] == ["done", "done"]
    # A steady tone is music, so it keeps its speed: six seconds stay six seconds.
    assert page["car_m4a"]["duration_ms"] == pytest.approx(6000, abs=40)
    assert -17 <= page["car_m4a"]["lufs"] <= -15 and page["car_m4a"]["true_peak_dbtp"] <= -1
    assert page["car_m4a"]["pinned"] is True and page["paced_mp4"]["pinned"] is False
    assert page["paced_mp4"]["mime_type"] == "video/mp4"
    assert page["artifact"]["id"] == source and page["status"] == "ready"
    mapped = studio.get(f"/api/artifacts/{page['paced_mp4']['id']}/time-map").json()
    assert mapped["output_duration_ms"] == page["paced_mp4"]["duration_ms"]
    assert studio.get(f"/api/artifacts/{source}/time-map").status_code == 404
    feed = studio.get("/api/rss").json()
    assert (feed["available"], feed["episode_count"]) == (vault_key, 1)
    assert not list((media.get_settings().media_dir / "scratch").iterdir())


def test_rendering_again_replaces_the_file_and_respects_an_unpinned_choice(studio, clips, work):
    video = uploaded(clips["talk"])
    render = lambda **o: studio.post(  # noqa: E731
        f"/api/videos/{video}/pace/render", json={"kind": "car_m4a", "overrides": o}
    )
    render()
    work()
    first = view(studio, video)["car_m4a"]
    assert (
        studio.patch(f"/api/artifacts/{first['id']}", json={"pinned": False}).json()["pinned"]
        is False
    )
    render(speech_speed=2, keep_music=False)
    work()
    second = view(studio, video)["car_m4a"]
    assert second["id"] != first["id"] and second["pinned"] is False
    assert second["duration_ms"] == pytest.approx(20_000, abs=40)
    assert (
        second["pacing"]["speech_speed"],
        view(studio, video)["effective_pacing"]["speech_speed"],
    ) == (2, 1.25)
    assert studio.get(f"/api/artifacts/{first['id']}/stream").status_code == 404
    with read_session() as session:
        assert session.query(MediaArtifact).filter_by(kind="car_m4a").count() == 1


def test_a_sound_only_talk_has_no_mp4(studio, clips):
    video = uploaded(clips["talk"])
    reply = studio.post(f"/api/videos/{video}/pace/render", json={"kind": "pace_mp4"})
    assert (reply.status_code, reply.json()["detail"]["code"]) == (422, "sound_only")


def test_analyze_fetches_the_sound_and_finds_the_pauses(studio, work):
    """A Gemini transcript runs without gaps, so until then nothing is claimed."""
    video = add_video("T", duration_sec=40)
    add_transcript(video, approx=True)
    assert view(studio, video)["silence_map"] is None
    assert studio.post(f"/api/videos/{video}/pace/analyze").status_code == 202
    work()
    page = view(studio, video)
    assert page["silence_map"]["source"] == "vad" and page["silence_map"]["music_analyzed"] is True
    assert page["silence_map"]["protected"] == [[0, pytest.approx(40_000, abs=100)]]
    assert page["waveform"] and page["job"] is None and page["status"] == "ready"


def test_exact_word_times_give_a_map_that_admits_what_it_cannot_hear(studio):
    video = add_video("words")
    add_transcript(
        video, words=[{"start": 0, "end": 1, "text": "a"}, {"start": 3, "end": 4, "text": "b"}]
    )
    found = view(studio, video)["silence_map"]
    assert (found["source"], found["music_analyzed"], found["pauses"]) == (
        "transcript",
        False,
        [[1000, 3000]],
    )


def test_reading_a_file_also_finds_its_pauses(studio, clips, work):
    from hashlib import sha256

    data = clips["video"].read_bytes()
    up = studio.post("/api/uploads/init", json={"name": "a.mp4", "size": len(data)}).json()
    studio.put(f"/api/uploads/{up['upload_id']}/chunk/0", content=data,
               headers={"x-chunk-sha256": sha256(data).hexdigest()})  # fmt: skip
    done = studio.post(f"/api/uploads/{up['upload_id']}/complete", json={}).json()
    work()
    assert view(studio, done["video_id"])["silence_map"]["source"] == "vad"
    with read_session() as session:
        assert session.query(MediaArtifact).one().origin == "upload"


def test_a_blocked_youtube_render_asks_for_the_file_and_can_be_tried_again(
    studio, clips, work, monkeypatch
):
    video = add_video("T", duration_sec=40)
    add_transcript(video)
    fake_downloads(monkeypatch, clips, blocked=True)
    studio.post(f"/api/videos/{video}/pace/render", json={"kind": "car_m4a"})
    work()
    failed = job_of(studio, video, "car_m4a")
    assert (failed["status"], failed["error_code"]) == ("failed", "needs_upload")
    page = view(studio, video)
    assert (page["status"], page["error_code"], page["job"]) == ("ready", None, None)

    fake_downloads(monkeypatch, clips)
    retried = studio.post(f"/api/jobs/{failed['job_id']}/retry", json={})
    assert (retried.status_code, retried.json()["status"]) == (202, "queued")
    work()
    assert view(studio, video)["car_m4a"]


def test_stopping_a_running_render_frees_the_lane_and_leaves_the_talk_ready(
    studio, clips, monkeypatch
):
    video = uploaded(clips["video"])
    studio.post(f"/api/videos/{video}/pace/render", json={"kind": "pace_mp4"})
    job_id = job_of(studio, video, "pace_mp4")["job_id"]

    def endless(_url, segments, folder, out, tick):
        while True:
            time.sleep(0.02)
            tick(0.5)

    monkeypatch.setattr(renders, "render_mp4", endless)
    monkeypatch.setattr(renders, "listen", lambda *_: None)
    lane = threading.Thread(target=worker.work_once, args=("w", jobs.MEDIA), daemon=True)
    lane.start()
    wait_for(lambda: job_of(studio, video, "pace_mp4")["progress"] >= 35)
    studio.post(f"/api/jobs/{job_id}/cancel")
    lane.join(5)
    assert not lane.is_alive()
    assert job_of(studio, video, "pace_mp4")["status"] == "cancelled"
    assert view(studio, video)["status"] == "ready"


def wait_for(done, seconds=8):
    until = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < until, "took too long"
        time.sleep(0.02)


def test_a_new_talk_is_read_while_a_render_runs_and_a_stop_loses_neither(
    studio, clips, monkeypatch
):
    """The whole worker process: both lanes, then the signal systemd sends."""
    video = uploaded(clips["video"])
    studio.post(f"/api/videos/{video}/pace/render", json={"kind": "pace_mp4"})
    fresh = studio.post("/api/videos/ingest", json={"url": YT_URL}).json()["video_id"]

    def endless(_url, segments, folder, out, tick):
        while True:
            time.sleep(0.02)
            tick(0.5)

    monkeypatch.setattr(renders, "render_mp4", endless)
    monkeypatch.setattr(renders, "listen", lambda *_: None)
    monkeypatch.setattr(worker, "IDLE_SEC", 0.05)
    monkeypatch.setattr(pipeline, "prune", broken)  # and maintenance failing doesn't stop them
    seen = {}

    def watch():
        try:
            wait_for(lambda: view(studio, fresh)["status"] == "ready")
            seen["render"] = job_of(studio, video, "pace_mp4")["status"]
        finally:
            os.kill(os.getpid(), signal.SIGTERM)

    before = {name: signal.getsignal(name) for name in (signal.SIGINT, signal.SIGTERM)}
    watcher = threading.Thread(target=watch)
    try:
        signal.signal(signal.SIGTERM, lambda *_: None)
        watcher.start()
        worker.main()
        watcher.join()
    finally:
        for name, handler in before.items():
            signal.signal(name, handler)
    assert seen == {"render": "running"}
    with read_session() as session:
        job = session.query(Job).filter_by(kind="pace_mp4").one()
        # Back in the queue, and being restarted isn't held against it.
        assert (job.status, job.attempt, job.claimed_by) == ("queued", 0, None)


def broken():
    raise RuntimeError("bad oembed")


def test_scratch_left_by_a_killed_worker_is_cleared(database):
    folder = cache.scratch_folder("gone")
    folder.mkdir(parents=True)
    (folder / "x").write_text("x")
    cache.clear_scratch()
    assert not folder.exists()


def test_time_left_is_shown_and_events_stay_few(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(renders.time, "monotonic", lambda: clock[0])
    sent = []

    class Context:
        def check_stopping(self): ...
        def progress(self, *shown):
            if not sent or sent[-1] != shown:
                sent.append(shown)

    tick = renders.Progress(Context()).step("Rendering", 0, 100, timed=True)
    for second in range(1, 101):  # 1% a second
        for part in range(4):
            clock[0] = second + part / 4
            tick(clock[0] / 100)
    assert len(sent) <= 101
    percent, label, eta = sent[49]
    assert label == "Rendering" and eta == pytest.approx(100 - percent, abs=2)


def test_the_time_a_talk_was_made_from_other_files_is_never_mistaken_for_it(
    studio, clips, work, monkeypatch
):
    """Reading again and the 30-day clean-up look at the talk's own file, not at a render of it."""
    video = uploaded(clips["video"])
    add_file(video, "paced_mp4", "rendered")
    add_file(video, "car_m4a", "rendered")
    with read_session() as session:
        assert media.source_artifact(session, video).kind == "video"
        assert media.source_artifact(session, video).duration_ms == 6000
    assert pipeline._measured_length(video) == 6
    lonely = add_video("only renders", source_url=None, platform="upload")
    add_file(lonely, "car_m4a", "rendered")
    reply = studio.post(f"/api/videos/{lonely}/transcribe", json={})
    assert reply.json()["detail"]["code"] == "needs_upload"


def test_a_talk_too_large_at_720p_is_fetched_at_480p(settings, tmp_path, clips, monkeypatch):
    asked = []

    def fake(args, _url, _timeout, tick):
        asked.append(args[1])
        if "480" in args[1]:
            shutil.copy(clips["video"], tmp_path / "f" / "source.mp4")
        else:
            (tmp_path / "f" / "source.mp4").write_bytes(clips["talk"].read_bytes())  # sound only

    monkeypatch.setattr(ytdlp, "run", fake)
    path = ytdlp.download_video("https://x.test", tmp_path / "f", lambda _: None)
    assert media.probe(path)["kind"] == "video"
    assert ["720" in asked[0], "480" in asked[1]] == [True, True]


def test_stopping_a_download_kills_it(settings, tmp_path):
    fake = tmp_path / "yt-dlp"
    fake.write_text("#!/bin/sh\necho ' 41.5%'\nexec sleep 30\n")
    fake.chmod(0o755)
    settings.ytdlp_binary = str(fake)
    shares = []

    def tick(share):
        shares.append(share)
        if share:
            raise jobs.Cancelled

    began = time.monotonic()
    with pytest.raises(jobs.Cancelled):
        ytdlp.download_audio("https://x.test", tmp_path / "f", tick)
    assert shares[-1] == 0.415 and time.monotonic() - began < 5


def test_status_of_the_video_is_untouched_by_a_crashed_render(studio, clips, work, monkeypatch):
    video = uploaded(clips["video"])
    studio.post(f"/api/videos/{video}/pace/render", json={"kind": "pace_mp4"})
    monkeypatch.setattr(renders, "render_mp4", lambda *_: broken())
    work()
    assert job_of(studio, video, "pace_mp4")["error_code"] == "internal"
    with read_session() as session:
        assert session.get_one(Video, video).status == "ready"


def test_stale_pace_map_and_waveform_are_discarded_if_source_changes(
    studio, clips, work, monkeypatch
):
    video = uploaded(clips["video"])
    assert studio.post(f"/api/videos/{video}/pace/analyze").status_code == 202

    def replace_mid_analysis(*_args):
        copy = media.get_settings().media_dir / "replacement.tmp"
        shutil.copy(clips["talk"], copy)
        with write_session() as session:
            media.store_artifact(session, owner(), video, copy, "upload")
            session.get_one(Video, video).silence_map = None
        return {
            "source": "vad",
            "music_analyzed": True,
            "min_pause_sec": 0.15,
            "pauses": [[1000, 3000]],
            "protected": [],
        }

    monkeypatch.setattr(renders.vad, "listen", replace_mid_analysis)
    work()
    with read_session() as session:
        saved = session.get_one(Video, video)
        assert saved.silence_map is None
        assert saved.waveform is None


def test_attaching_the_file_carries_on_with_the_render_and_pays_for_nothing(
    studio, clips, work, monkeypatch
):
    """The talk is read already. Only its render waited for the file."""
    video = add_video("T", duration_sec=6)
    add_transcript(video)
    fake_downloads(monkeypatch, clips, blocked=True)
    for kind in ("car_m4a", "pace_mp4"):
        studio.post(f"/api/videos/{video}/pace/render", json={"kind": kind})
    work()
    before = view(studio, video)["transcript"]
    monkeypatch.setattr(pipeline, "available_providers", lambda _user: set())  # no key, no credit
    sent = attach(studio, video, clips["video"])
    assert sent.status_code == 202, sent.text
    assert (sent.json()["video_id"], bool(sent.json()["job_id"])) == (video, True)
    work()
    page = view(studio, video)
    assert page["car_m4a"] and page["paced_mp4"] and page["transcript"] == before
    with read_session() as session:
        assert session.query(UsageLedger).count() == 0
        assert session.query(Job).filter(Job.kind.in_(jobs.READING)).count() == 0


def test_a_sound_file_restarts_only_what_sound_is_enough_for(studio, clips, work, monkeypatch):
    video = add_video("T", duration_sec=40)
    add_transcript(video)
    fake_downloads(monkeypatch, clips, blocked=True)
    studio.post(f"/api/videos/{video}/pace/render", json={"kind": "pace_mp4"})
    work()
    attach(studio, video, clips["talk"])
    work()
    page = view(studio, video)
    assert page["artifact"]["kind"] == "audio" and page["silence_map"]["source"] == "vad"
    assert job_of(studio, video, "pace_mp4")["error_code"] == "needs_upload"


@pytest.mark.parametrize("way", ["upload", "retry"])
def test_a_part_meant_for_the_podcast_never_becomes_the_whole_talk(
    studio, clips, work, monkeypatch, way
):
    video = add_video("T", duration_sec=40)
    add_transcript(video)
    fake_downloads(monkeypatch, clips, blocked=True)
    part = {
        "chapter_start_sec": 10,
        "chapter_end_sec": 20,
        "speech_speed": 1.5,
        "keep_music": False,
    }
    studio.post(f"/api/videos/{video}/pace/render", json={"kind": "car_m4a", "overrides": part})
    work()
    failed = job_of(studio, video, "car_m4a")
    assert failed["error_code"] == "needs_upload"
    if way == "upload":
        assert attach(studio, video, clips["talk"]).status_code == 202
    else:
        fake_downloads(monkeypatch, clips)
        studio.post(f"/api/jobs/{failed['job_id']}/retry", json={})
    work()
    made = view(studio, video)["car_m4a"]
    assert made["pinned"] and made["pacing"].items() >= part.items()
    assert made["duration_ms"] == pytest.approx(10_000 / 1.5, abs=40)


def test_a_part_that_the_attached_file_does_not_have_is_refused_and_says_so(
    studio, clips, work, monkeypatch
):
    video = add_video("T", duration_sec=100)
    fake_downloads(monkeypatch, clips, blocked=True)
    part = {"chapter_start_sec": 60, "chapter_end_sec": 90}
    studio.post(f"/api/videos/{video}/pace/render", json={"kind": "car_m4a", "overrides": part})
    work()
    attach(studio, video, clips["talk"])  # 40 s
    work()
    assert view(studio, video)["artifact"] and view(studio, video)["car_m4a"] is None
    assert job_of(studio, video, "car_m4a")["error_code"] == "bad_range"


@pytest.mark.parametrize("read", [False, True])
def test_a_file_for_a_talk_that_could_not_be_read_is_free_unless_reading_was_asked_for(
    studio, clips, work, monkeypatch, read
):
    """A post on X that never opened, and a talk whose overview failed: both only want a render."""
    unread = add_video(
        "x", platform="x", source_url="https://x.com/a/status/1", duration_sec=0, status="failed",
        error_code="blocked", error_message="X blocked this server.",
    )  # fmt: skip
    half = add_video("half", duration_sec=6, error_code="quota", error_message="Out of quota.")
    add_transcript(half)
    fake_downloads(monkeypatch, clips, blocked=True)
    for video in (unread, half):
        studio.post(f"/api/videos/{video}/pace/render", json={"kind": "pace_mp4"})
        work()
        before = view(studio, video)
        assert attach(studio, video, clips["video"], read=read).status_code == 202
        with read_session() as session:
            asked = session.query(Job).filter_by(video_id=video, kind="ingest").count()
            assert (asked, session.query(UsageLedger).filter_by(status="reserved").count() > 0) == (
                int(read), read,
            )  # fmt: skip
        if read:
            continue
        work()
        page = view(studio, video)
        assert page["paced_mp4"] and page["duration_sec"] == 6
        same = ("status", "error_code", "transcript")
        assert [page[name] for name in same] == [before[name] for name in same]


def test_fetching_a_talk_of_unknown_length_settles_its_length(studio, work):
    video = add_video("x", platform="x", duration_sec=0, status="failed", error_code="blocked")
    studio.post(f"/api/videos/{video}/pace/render", json={"kind": "pace_mp4"})
    work()
    page = view(studio, video)
    assert page["paced_mp4"] and (page["duration_sec"], page["status"]) == (6, "failed")


def attach(api, video, clip, **more):
    data = clip.read_bytes()
    body = {"name": clip.name, "size": len(data), "video_id": video}
    url = f"/api/uploads/{api.post('/api/uploads/init', json=body).json()['upload_id']}"
    api.put(f"{url}/chunk/0", content=data)
    return api.post(f"{url}/complete", json=more)


def test_a_part_outside_the_talk_is_never_rendered_as_the_whole_of_it(
    studio, clips, work, monkeypatch
):
    video = uploaded(clips["video"])
    render = lambda video, **part: studio.post(  # noqa: E731
        f"/api/videos/{video}/pace/render", json={"kind": "car_m4a", "overrides": part}
    )
    for start, end in ((8, 9), (3, 2), (0, 100)):
        reply = render(video, chapter_start_sec=start, chapter_end_sec=end)
        assert (reply.status_code, reply.json()["detail"]["code"]) == (422, "bad_range")
    change = {"chapter_start_sec": 8, "chapter_end_sec": 9}
    assert studio.patch(f"/api/videos/{video}/overrides", json=change).status_code == 422
    # The site said 100 s, and the file turns out to have 40.
    longer = add_video("fetched", duration_sec=100)
    assert render(longer, chapter_start_sec=60, chapter_end_sec=90).status_code == 202
    work()
    assert job_of(studio, longer, "car_m4a")["error_code"] == "bad_range"
    assert view(studio, longer)["car_m4a"] is None
    assert view(studio, longer)["artifact"] is None  # nor is the wrong file kept


def test_of_two_jobs_in_one_second_the_later_one_counts(studio):
    video, user_id = add_video(), owner()
    with write_session() as session:
        for number, status in enumerate(["failed", "done", "queued"]):
            session.add(
                Job(id=f"{9 - number}", user_id=user_id, video_id=video, kind="car_m4a",
                    status=status, created_at=1000)
            )  # fmt: skip
            session.flush()
    assert job_of(studio, video, "car_m4a")["status"] == "queued"
