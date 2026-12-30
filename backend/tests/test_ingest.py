import json
import time

import httpx
import pytest
from sqlalchemy import func, select
from world import (
    COUNT,
    GEMINI,
    SARVAM,
    YT_API,
    YT_URL,
    SarvamBatch,
    fake_downloads,
    open_world,
    sarvam_words,
    video_item,
)

from lucid_core import jobs, pipeline, transcribe
from lucid_core.db import read_session, write_session
from lucid_core.errors import LucidError
from lucid_core.models import (
    Analysis,
    CommentsCache,
    Job,
    JobEvent,
    MediaArtifact,
    UsageLedger,
    Video,
)

X_URL = "https://x.com/GoogleDeepMind/status/2136144985380864079"


@pytest.fixture(autouse=True)
def _fast_polls(monkeypatch):
    monkeypatch.setattr(transcribe, "SARVAM_POLL_SEC", 0)


@pytest.fixture
def studio(keys, web, clips, monkeypatch, request):
    """Signed-in client with scripted providers. Keys must be set before the app starts."""
    open_world(web)
    fake_downloads(monkeypatch, clips)
    return request.getfixturevalue("api")


def ingest(client, url=YT_URL, **body):
    return client.post("/api/videos/ingest", json={"url": url, **body})


def code(reply):
    return reply.json()["detail"]["code"]


def ledger():
    with read_session() as session:
        rows = session.scalars(select(UsageLedger)).all()
        return [(r.endpoint, r.status, r.actual_micro_usd) for r in rows]


def test_english_youtube_talk_is_read_by_gemini_without_downloading(studio, web, work):
    made = ingest(studio)
    assert made.status_code == 202
    video_id = made.json()["video_id"]
    assert studio.get(f"/api/videos/{video_id}").json()["status"] == "queued"
    work()
    video = studio.get(f"/api/videos/{video_id}").json()
    assert (video["status"], video["job"]["status"]) == ("ready", "done")
    assert video["transcript"]["engine"] == "gemini-url"
    assert video["transcript"]["timestamps_approx"] is True
    assert video["indic_mode"] is False
    assert video["summary"]["tldr"] == "Share before you take."
    # In time order, and snapped to real transcript lines (0 s and 6 s would be one paragraph here).
    assert [r["start"] for r in video["summary"]["summary"]] == sorted(
        r["start"] for r in video["summary"]["summary"]
    )
    point = video["insights"]["groups"][0]["points"][0]
    assert [s["kind"] for s in point["spans"]] == ["plain", "key", "plain", "quote", "plain"]
    first = web.body(GEMINI, 0)["contents"][0]["parts"][0]
    assert first["fileData"]["fileUri"] == YT_URL
    comments = studio.get(f"/api/videos/{video_id}/comments").json()
    assert (comments["comments"][0]["likes"], comments["tldr"]) == (42, "Viewers loved it.")
    # transcript + overview + comments, each 1000 in and 100 out at flash-lite prices
    assert ledger() == [("ingest", "settled", 3 * 550)]


def test_same_link_opens_the_saved_video(studio, work):
    first = ingest(studio).json()
    work()
    again = ingest(studio, "https://youtu.be/R3No-fFeiKs?t=5").json()
    assert again == {"video_id": first["video_id"], "job_id": None, "duplicate": True}
    forced = ingest(studio, force=True).json()
    assert forced["video_id"] == first["video_id"] and forced["job_id"]


def test_tamil_talk_read_by_sarvam_is_heard_once_and_stays_tamil(studio, web, work):
    web.on("GET", f"{YT_API}/videos", video_item("Thiruppavai pasuram 11"))
    batch = SarvamBatch(web)
    video_id = ingest(studio, engine="sarvam").json()["video_id"]
    work()
    video = studio.get(f"/api/videos/{video_id}").json()
    assert video["transcript"]["engine"] == "sarvam"
    assert video["transcript"]["language_code"] == "en-IN"
    # Sarvam said en-IN and the overview said "none", but the words themselves are Tamil terms.
    assert (video["indic_mode"], video["native_lang"]) == (True, "ta")
    assert (batch.created, batch.started) == (1, 1)
    sent = web.body(f"{SARVAM}/job/v1", 0)["job_parameters"]
    assert (sent["model"], sent["mode"], sent["language_code"]) == (
        "saaras:v4",
        "codemix",
        "unknown",
    )
    assert "Andal" in sent["keyterms"] and len(sent["keyterms"]) <= 50
    storage = web.calls("https://storage.test/")
    assert storage and all("api-subscription-key" not in r.headers for r in storage)
    assert video["waveform"]["source"] == "audio" and len(video["waveform"]["bars"]) == 140


def test_a_tamil_word_in_the_title_alone_does_not_stick(studio, web, work):
    web.on("GET", f"{YT_API}/videos", video_item("A week in Tamil Nadu"))
    video_id = ingest(studio, engine="gemini").json()["video_id"]
    assert studio.get(f"/api/videos/{video_id}").json()["native_lang"] == "ta"
    work()
    assert studio.get(f"/api/videos/{video_id}").json()["native_lang"] is None


def test_tamil_talk_on_a_blocked_server_is_read_without_trying_a_download(
    studio, web, work, clips, monkeypatch
):
    web.on("GET", f"{YT_API}/videos", video_item("Thiruppavai pasuram 11"))
    asked = fake_downloads(monkeypatch, clips, blocked=True)
    video_id = ingest(studio).json()["video_id"]
    work()
    assert asked == []
    assert studio.get(f"/api/videos/{video_id}").json()["transcript"]["engine"] == "gemini-url"


def test_when_every_route_fails_the_page_says_blocked(studio, web, work, clips, monkeypatch):
    fake_downloads(monkeypatch, clips, blocked=True)
    web.on("POST", GEMINI, httpx.Response(500))
    video_id = ingest(studio).json()["video_id"]
    work()
    video = studio.get(f"/api/videos/{video_id}").json()
    assert (video["status"], video["error_code"]) == ("failed", "blocked")
    assert ledger() == [("ingest", "released", 0)]


def test_x_video_is_fetched_and_plays_from_our_stream(studio, web, work, clips, monkeypatch):
    info = {"title": "Robots", "uploader": "Google DeepMind", "duration": 6}
    fake_downloads(monkeypatch, clips, metadata=info)
    video_id = ingest(studio, X_URL).json()["video_id"]
    work()
    video = studio.get(f"/api/videos/{video_id}").json()
    assert (video["platform"], video["status"], video["artifact"]["kind"]) == (
        "x",
        "ready",
        "video",
    )
    assert video["transcript"]["engine"] == "gemini-audio"
    part = studio.get(
        f"/api/artifacts/{video['artifact']['id']}/stream", headers={"Range": "bytes=0-9"}
    )
    assert part.status_code == 206
    comments = studio.get(f"/api/videos/{video_id}/comments").json()
    assert (comments["status"], comments["message"]) == (
        "unsupported", "Comments aren't available for X videos",
    )  # fmt: skip


def test_x_post_without_a_video_still_gets_a_page(studio):
    made = ingest(studio, "https://x.com/pranvtwt/status/2128098883616075968").json()
    assert made["job_id"] is None
    video = studio.get(f"/api/videos/{made['video_id']}").json()
    assert video["status"] == "failed" and video["error_message"]


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        ({"items": []}, "deleted"),
        (video_item(status__privacyStatus="private"), "private"),
        (video_item(status__privacyStatus="unlisted"), "unlisted"),
        (
            video_item(contentDetails__contentRating={"ytRating": "ytAgeRestricted"}),
            "age_restricted",
        ),
        (video_item(snippet__liveBroadcastContent="live"), "not_ready"),
        (video_item(duration="PT5H"), "too_long"),
    ],
)
def test_videos_we_cannot_open_are_refused_before_any_job(studio, web, item, expected):
    web.on("GET", f"{YT_API}/videos", item)
    reply = ingest(studio)
    assert (reply.status_code, code(reply)) == (422, expected)
    assert ledger() == [] and studio.get("/api/videos").json() == []


def test_embed_disabled_video_gets_its_own_copy(studio, web, work):
    web.on("GET", f"{YT_API}/videos", video_item(status__embeddable=False))
    video_id = ingest(studio).json()["video_id"]
    work()
    video = studio.get(f"/api/videos/{video_id}").json()
    assert video["embeddable"] is False and video["artifact"]["mime_type"] == "video/mp4"


def test_a_full_disk_only_costs_the_copy(studio, web, work, monkeypatch):
    # Less than twice the talk's 180 MB, which joining picture and sound can need.
    usage = type("Usage", (), {"free": 300 * 1024**2})
    monkeypatch.setattr(pipeline.media.shutil, "disk_usage", lambda _path: usage)
    pipeline.get_settings().disk_free_floor_gb = 0
    web.on("GET", f"{YT_API}/videos", video_item(status__embeddable=False))
    video_id = ingest(studio).json()["video_id"]
    work()
    video = studio.get(f"/api/videos/{video_id}").json()
    assert (video["status"], video["artifact"]) == ("ready", None)


def test_silence_is_explained(studio, web, work):
    from fakes import gemini_reply

    web.on("POST", GEMINI, gemini_reply({"language": "en", "segments": []}))
    video_id = ingest(studio).json()["video_id"]
    work()
    assert studio.get(f"/api/videos/{video_id}").json()["error_code"] == "no_speech"


@pytest.mark.parametrize(
    ("providers", "indic", "expected"),
    [
        ({"gemini", "sarvam"}, True, ["gemini-url", "sarvam", "captions"]),
        ({"gemini", "sarvam"}, False, ["gemini-url", "captions", "sarvam"]),
        ({"sarvam"}, True, ["sarvam", "captions"]),
    ],
)
def test_youtube_links_try_gemini_first(providers, indic, expected):
    assert pipeline.plan_engines("auto", "youtube", 911, indic, providers, False) == expected


def test_a_file_we_already_have_goes_to_sarvam_first_when_indic():
    both = {"gemini", "sarvam"}
    assert pipeline.plan_engines("auto", "upload", 911, True, both, True)[0] == "sarvam"


@pytest.mark.parametrize("has_media", [False, True])
def test_captions_never_turn_into_a_paid_transcription(has_media):
    both = {"gemini", "sarvam"}
    plan = pipeline.plan_engines
    assert plan("captions", "youtube", 911, False, both, has_media) == ["captions"]
    for platform in ("upload", "x"):
        with pytest.raises(LucidError) as error:
            plan("captions", platform, 911, False, both, has_media)
        assert error.value.code == "no_captions"


def test_missing_keys_are_named(web, clips, monkeypatch, api):
    fake_downloads(monkeypatch, clips, metadata={"title": "Talk", "duration": 100})
    open_world(web)
    reply = ingest(api, X_URL)
    assert (reply.status_code, code(reply)) == (424, "missing_key")


def test_long_tamil_talk_asks_before_spending(studio, web):
    web.on("GET", f"{YT_API}/videos", video_item("Thiruppavai", duration="PT1H4M43S"))
    estimate = studio.post("/api/videos/estimate", json={"url": YT_URL}).json()
    assert estimate["requires_confirmation"] and 330_000 < estimate["micro_usd"] < 400_000
    reply = ingest(studio)
    assert (reply.status_code, code(reply)) == (409, "needs_confirmation")
    assert studio.get("/api/videos").json() == []  # nothing half-created
    agreed = reply.json()["detail"]["estimated_micro_usd"]
    assert ingest(studio, confirmed_max_micro_usd=agreed).status_code == 202


# Crashes, retries and cancelling ----------------------------------------------------------------


def expire_lease():
    with write_session() as session:
        session.scalar(select(Job)).lease_expires_at = int(time.time()) - 1


class Killed(BaseException):
    """Stands in for `kill -9`: nothing in the pipeline may catch it."""


def test_worker_killed_while_sarvam_works_resumes_the_same_paid_job(studio, web, work):
    web.on("GET", f"{YT_API}/videos", video_item("Thiruppavai pasuram 11"))
    batch = SarvamBatch(web)
    video_id = ingest(studio, engine="sarvam").json()["video_id"]

    def die():
        if batch.started:
            raise Killed

    batch.on_status = die
    with pytest.raises(Killed):
        work("worker-1")
    with read_session() as session:
        job = session.scalar(select(Job))
        assert (job.status, job.provider_job_id) == ("running", "job-1")
    work("worker-2")  # the lease is still held, so nothing happens
    assert studio.get(f"/api/videos/{video_id}").json()["status"] == "working"

    batch.on_status = lambda: None
    expire_lease()
    work("worker-2")
    assert studio.get(f"/api/videos/{video_id}").json()["status"] == "ready"
    assert (batch.created, batch.started) == (1, 1)
    [(_, status, spent)] = ledger()
    # 40 s of Sarvam at 5,167 per minute, plus one overview and one comments summary
    assert (status, spent) == ("settled", 3445 + 2 * 550)


def test_a_worker_that_lost_its_lease_cannot_change_the_job(studio):
    job_id = ingest(studio).json()["job_id"]
    jobs.claim("slow")
    expire_lease()
    assert jobs.claim("fast").id == job_id
    with pytest.raises(jobs.LostLease):
        jobs.finish(job_id, "slow", "done")
    with pytest.raises(jobs.LostLease):
        jobs.renew(job_id, "slow")


def test_a_worker_that_lost_its_lease_cannot_replace_the_transcript(studio, work):
    reply = ingest(studio).json()
    slow = pipeline.JobContext(jobs.claim("slow").id, "slow")
    expire_lease()
    work("fast")
    with read_session() as session:
        video = session.get_one(Video, reply["video_id"])
    before = studio.get(f"/api/videos/{video.id}").json()
    assert before["status"] == "ready"
    late = transcribe.Result("captions", "en", [{"start": 0, "end": 1, "text": "Late."}], [])
    with pytest.raises(jobs.LostLease):
        pipeline._store_transcript(video, late, slow)
    with pytest.raises(jobs.LostLease):
        pipeline._save_waveform(video.id, {}, slow)
    assert studio.get(f"/api/videos/{video.id}").json() == before


def test_a_job_that_keeps_crashing_is_given_up(studio):
    video_id = ingest(studio).json()["video_id"]
    for _ in range(3):
        assert jobs.claim("w")
        expire_lease()
    assert jobs.claim("w") is None
    assert studio.get(f"/api/videos/{video_id}").json()["error_code"] == "crashed"
    assert ledger() == [("ingest", "released", 0)]


def test_retry_keeps_what_was_paid_for(studio, web, work):
    web.on("GET", f"{YT_API}/videos", video_item("Thiruppavai pasuram 11"))
    batch = SarvamBatch(web)
    web.on("POST", GEMINI, httpx.Response(500))
    made = ingest(studio, engine="sarvam").json()
    work()
    video = studio.get(f"/api/videos/{made['video_id']}").json()
    assert (video["status"], video["job"]["status"]) == ("ready", "failed")  # transcript is there
    from world import gemini

    web.on("POST", GEMINI, gemini)
    assert studio.post(f"/api/jobs/{made['job_id']}/retry", json={}).status_code == 202
    work()
    video = studio.get(f"/api/videos/{made['video_id']}").json()
    assert video["job"]["status"] == "done" and video["summary"]
    assert batch.created == 1
    assert len(web.calls(f"{SARVAM}/job/v1/download-files")) == 1  # the transcript was reused
    assert ledger() == [("ingest", "settled", 3445), ("retry", "settled", 1100)]


def test_cancel_before_and_during(studio, web, work, monkeypatch):
    made = ingest(studio).json()
    assert studio.post(f"/api/jobs/{made['job_id']}/cancel").json()["status"] == "cancelled"
    assert ledger() == [("ingest", "released", 0)]
    again = ingest(studio).json()
    original = pipeline._run_engine

    def cancel_midway(*args):
        studio.post(f"/api/jobs/{again['job_id']}/cancel")
        return original(*args)

    monkeypatch.setattr(pipeline, "_run_engine", cancel_midway)
    work()
    assert studio.get(f"/api/jobs/{again['job_id']}").json()["status"] == "cancelled"


def test_events_replay_from_last_event_id(studio, work):
    import asyncio

    from lucid_api.routers.jobs import event_messages

    made = ingest(studio).json()
    work()
    with read_session() as session:
        ids = session.scalars(select(JobEvent.id)).all()
        user_id = session.scalar(select(Video.user_id))

    async def read(last, count):
        stream = event_messages(user_id, last)
        return [await anext(stream) for _ in range(count)]

    replay = asyncio.run(read(str(ids[1]), len(ids) - 1))
    assert replay[0] == ": connected\n\n"
    assert [int(m.split("\n")[0][4:]) for m in replay[1:]] == ids[2:]
    assert '"status": "done"' in replay[-1] and made["job_id"] in replay[-1]
    assert asyncio.run(read(None, 1)) == [": connected\n\n"]  # a new page isn't sent old news


def test_quiet_stream_sends_heartbeats(studio, settings, monkeypatch):
    import asyncio

    from lucid_api.routers import jobs as route
    from lucid_core.config import get_settings

    monkeypatch.setattr(route, "POLL_SEC", 0.01)
    get_settings().sse_heartbeat_sec = 0.02

    async def second():
        stream = route.event_messages("nobody", None)
        await anext(stream)
        return await anext(stream)

    assert asyncio.run(second()) == ": ping\n\n"


# Thirty-day rule --------------------------------------------------------------------------------


def a_month_later(monkeypatch):
    later = int(time.time()) + 31 * 86400
    monkeypatch.setattr(pipeline, "now", lambda: later)
    pipeline.prune()
    return later


def test_youtube_api_data_is_fetched_afresh_after_31_days(studio, web, work, monkeypatch):
    video_id = ingest(studio).json()["video_id"]
    work()
    pipeline.prune()
    assert studio.get(f"/api/videos/{video_id}").json()["title"] == "Machine learning talk"

    web.on("GET", f"{YT_API}/videos", video_item("New title", status__embeddable=False))
    later = a_month_later(monkeypatch)
    with read_session() as session:
        assert session.scalar(select(func.count()).select_from(CommentsCache)) == 0
        assert not session.scalars(select(Analysis).where(Analysis.kind == "comments")).all()
        video = session.get(Video, video_id)
        assert (video.title, video.embeddable) == ("New title", False)
        assert video.metadata_expires_at == later + 30 * 86400
    assert studio.get(f"/api/videos/{video_id}").json()["transcript"]  # our own work stays


@pytest.mark.parametrize("measured", [False, True])
def test_youtube_api_data_that_cannot_be_refreshed_is_dropped(studio, web, monkeypatch, measured):
    web.on("GET", f"{YT_API}/videos", video_item(duration="PT90S", status__embeddable=False))
    video_id = ingest(studio).json()["video_id"]
    if measured:
        with write_session() as session:
            row = {"kind": "audio", "mime_type": "audio/mpeg", "file_path": "x", "sha256": "x", "origin": "fetched"}  # fmt: skip
            user_id = session.get(Video, video_id).user_id
            session.add(
                MediaArtifact(
                    user_id=user_id, video_id=video_id, size_bytes=1, duration_ms=88_000, **row
                )
            )
    web.on("GET", f"{YT_API}/videos", httpx.Response(500))
    later = a_month_later(monkeypatch)
    with read_session() as session:
        video = session.get(Video, video_id)
        assert (video.title, video.description) == ("oEmbed title", "")
        assert video.metadata_expires_at == later + 3600
        # Our own file still says how long it is, and oEmbed only describes embeddable videos.
        assert (video.duration_sec, video.embeddable) == (88 if measured else 0, True)


def test_comments_states(studio, web, work):
    video_id = ingest(studio).json()["video_id"]
    disabled = {"error": {"errors": [{"reason": "commentsDisabled"}]}}
    web.on("GET", f"{YT_API}/commentThreads", httpx.Response(403, json=disabled))
    assert studio.get(f"/api/videos/{video_id}/comments").json()["status"] == "disabled"
    quota = {"error": {"errors": [{"reason": "quotaExceeded"}]}}
    web.on("GET", f"{YT_API}/commentThreads", httpx.Response(403, json=quota))
    refreshed = studio.post(f"/api/videos/{video_id}/comments/refresh").json()
    assert refreshed["status"] == "failed" and "quota" in refreshed["message"]


def test_sarvam_answer_without_word_times_is_marked_approximate():
    result = transcribe.sarvam_result({"transcript": "one two three four", "words": None}, 8)
    assert result.approx and result.paragraphs == [
        {"text": "one two three four", "start": 0, "end": 8.0}
    ]
    assert transcribe.sarvam_result(sarvam_words(), 15).approx is False


def test_gemini_windows_accept_absolute_and_window_relative_times():
    absolute = [{"start": "20:04", "text": "a"}, {"start": "39:59", "text": "b"}]
    relative = [{"start": "0:04", "text": "a"}, {"start": "19:59", "text": "b"}]
    expected = [(1204, 2399), (2399, 2400)]
    for raw in (absolute, relative):
        assert [
            (s["start"], s["end"]) for s in transcribe.window_segments(raw, 1200, 2400)
        ] == expected
    messy = [
        {"start": "bad", "text": "x"},
        {"start": "9:00", "text": "late"},
        {"start": "1:00", "text": "back"},
    ]
    assert [s["start"] for s in transcribe.window_segments(messy, 0, 600)] == [540, 540]
    clip = [
        {"start": "0:00", "text": "a"},
        {"start": "8:20", "text": "b"},
        {"start": "16:41", "text": "c"},
    ]
    assert [s["start"] for s in transcribe.window_segments(clip, 1000, 2000, relative=True)] == [
        1000,
        1500,
        2000,
    ]


# Money: retries, partial failures and resuming ---------------------------------------------------


def spend_already(micro):
    from lucid_core.budget import month_key

    with write_session() as session:
        user_id = session.scalar(select(Video.user_id))
        session.add(
            UsageLedger(
                user_id=user_id, endpoint="x", provider="x", status="settled", month_ym=month_key(),
                estimated_micro_usd=micro, actual_micro_usd=micro,
            )
        )  # fmt: skip


def test_retry_after_sarvam_failed_reserves_a_whole_new_transcription(studio, web, work):
    web.on("GET", f"{YT_API}/videos", video_item("Thiruppavai", duration="PT1H"))
    batch = SarvamBatch(web)
    agreed = code_detail(ingest(studio, engine="sarvam"))["estimated_micro_usd"]
    made = ingest(studio, engine="sarvam", confirmed_max_micro_usd=agreed).json()
    batch.on_status = lambda: setattr(batch, "state", "Failed" if batch.started else "Accepted")
    work()
    assert (batch.created, batch.started) == (1, 1)

    retry = f"/api/jobs/{made['job_id']}/retry"
    asked = studio.post(retry, json={})
    assert code(asked) == "needs_confirmation"
    assert code_detail(asked)["estimated_micro_usd"] == agreed
    spend_already(14_664_280)
    assert code(studio.post(retry, json={"confirmed_max_micro_usd": agreed})) == "over_cap"
    assert batch.created == 1


def code_detail(reply):
    return reply.json()["detail"]


def test_retry_while_sarvam_still_works_reserves_only_the_reading(studio, web, work, monkeypatch):
    web.on("GET", f"{YT_API}/videos", video_item("Thiruppavai", duration="PT1H"))
    batch = SarvamBatch(web)
    agreed = code_detail(ingest(studio, engine="sarvam"))["estimated_micro_usd"]
    made = ingest(studio, engine="sarvam", confirmed_max_micro_usd=agreed).json()
    monkeypatch.setattr(transcribe, "SARVAM_GIVE_UP_SEC", -1)
    batch.on_status = lambda: setattr(batch, "state", "Running" if batch.started else "Accepted")
    work()
    assert studio.get(f"/api/jobs/{made['job_id']}").json()["error_code"] == "provider_timeout"
    assert studio.post(f"/api/jobs/{made['job_id']}/retry", json={}).status_code == 202
    monkeypatch.setattr(transcribe, "SARVAM_GIVE_UP_SEC", 60)
    batch.on_status = lambda: setattr(batch, "state", "Completed")
    work()
    assert studio.get(f"/api/jobs/{made['job_id']}").json()["status"] == "done"
    assert (batch.created, batch.started) == (1, 1)


def test_a_fallback_never_spends_more_than_was_agreed(studio, web, work, clips):
    """Sarvam takes the money and fails: Gemini isn't paid on top without asking."""
    batch = SarvamBatch(web)
    video_id = ingest(studio, X_URL).json()["video_id"]
    with write_session() as session:
        video = session.get(Video, video_id)
        user_id, video.platform = video.user_id, "upload"
        import shutil

        from lucid_core import media

        media.get_settings().media_dir.mkdir(exist_ok=True)
        copy = shutil.copy(clips["talk"], media.get_settings().media_dir / "copy.mp3")
        media.store_artifact(session, user_id, video_id, pipeline.Path(copy))
        video.native_lang, video.indic_mode, video.duration_sec = "ta", True, 40
    made = studio.post(f"/api/videos/{video_id}/transcribe", json={}).json()
    with read_session() as session:
        assert session.get(Job, made["job_id"]).params["engines"] == ["sarvam", "gemini-audio"]
    batch.on_status = lambda: setattr(batch, "state", "Failed" if batch.started else "Accepted")
    work()
    assert studio.get(f"/api/jobs/{made['job_id']}").json()["error_code"] == "provider_failed"
    assert web.calls(GEMINI) == []


def test_every_gemini_window_is_paid_and_kept_when_one_fails(studio, web, work):
    from fakes import gemini_reply
    from world import gemini

    asked = []

    def answer(cut_off):
        def reply(request):
            import json

            part = json.loads(request.content)["contents"][0]["parts"][0]
            if "fileData" not in part:
                return gemini(request)
            start = part["videoMetadata"]["startOffset"]
            asked.append(start)
            made = {"language": "en", "segments": [{"start": "00:01", "text": "Hello."}]}
            return gemini_reply(made, finish="MAX_TOKENS" if cut_off and start == "0s" else "STOP")

        return reply

    web.on("GET", f"{YT_API}/videos", video_item(duration="PT1H"))
    web.on("POST", GEMINI, answer(cut_off=True))
    made = ingest(studio, engine="gemini").json()
    work()
    with read_session() as session:
        assert sorted(session.scalar(select(Job)).provider_state["windows"]) == ["1", "2"]
    assert ledger() == [("ingest", "settled", 3 * 550)]
    assert sorted(asked) == ["0s", "1200s", "2400s"]

    web.on("POST", GEMINI, answer(cut_off=False))
    studio.post(f"/api/jobs/{made['job_id']}/retry", json={})
    with read_session() as session:
        [first, retry] = session.scalars(select(UsageLedger).order_by(UsageLedger.created_at, UsageLedger.endpoint)).all()  # fmt: skip
        assert 0 < retry.estimated_micro_usd < first.estimated_micro_usd
    work()
    assert asked[3:] == ["0s"]
    assert studio.get(f"/api/jobs/{made['job_id']}").json()["status"] == "done"


def test_reclaimed_sarvam_job_does_not_need_the_download_again(
    studio, web, work, clips, monkeypatch
):
    web.on("GET", f"{YT_API}/videos", video_item("Thiruppavai pasuram 11"))
    batch = SarvamBatch(web)
    video_id = ingest(studio, engine="sarvam").json()["video_id"]

    def die():
        if batch.started:
            raise Killed

    batch.on_status = die
    with pytest.raises(Killed):
        work("worker-1")
    asked = fake_downloads(monkeypatch, clips, blocked=True)
    batch.on_status = lambda: None
    expire_lease()
    work("worker-2")
    assert studio.get(f"/api/videos/{video_id}").json()["status"] == "ready"
    assert asked == [] and batch.created == 1


def test_short_talk_uses_sarvams_direct_call(studio, web, work, clips, monkeypatch):
    from lucid_core import media, ytdlp

    def short(_url, folder, _tick):
        folder.mkdir(parents=True)
        return media.speech_audio(clips["talk"], folder / "short.mp3", 0, 20)

    monkeypatch.setattr(ytdlp, "download_audio", short)
    video_id = ingest(studio, engine="sarvam").json()["video_id"]
    work()
    assert studio.get(f"/api/videos/{video_id}").json()["transcript"]["engine"] == "sarvam"
    [call] = web.calls(SARVAM)
    assert b"codemix" in call.content and b"saaras:v4" in call.content
    # 20 s at 5,167 per minute (the MP3 is a few ms longer), one overview, one comments summary
    [(_, status, spent)] = ledger()
    assert status == "settled" and 1723 <= spent - 2 * 550 <= 1735


# Without a YouTube key ----------------------------------------------------------------------------


@pytest.fixture
def keyless(keys, monkeypatch, studio):
    from lucid_core.config import get_settings

    get_settings().provider_keys["youtube"] = ""
    return studio


def test_a_blocked_server_without_a_youtube_key_still_reads_public_links(
    keyless, web, work, clips, monkeypatch
):
    fake_downloads(monkeypatch, clips, blocked=True)
    video_id = ingest(keyless).json()["video_id"]
    work()
    video = keyless.get(f"/api/videos/{video_id}").json()
    assert (video["title"], video["duration_sec"]) == ("oEmbed title", 911)
    assert video["transcript"]["engine"] == "gemini-url"


def test_without_any_way_to_learn_the_length_nothing_is_spent(keyless, web, clips, monkeypatch):
    web.on("POST", COUNT, httpx.Response(400))
    fake_downloads(monkeypatch, clips, blocked=True)
    assert code(ingest(keyless)) == "blocked"
    fake_downloads(monkeypatch, clips, metadata={"title": "Talk"})
    assert code(ingest(keyless)) == "not_ready"
    fake_downloads(monkeypatch, clips, metadata={"title": "T", "duration": 9, "availability": "unlisted"})  # fmt: skip
    assert code(ingest(keyless)) == "unlisted"
    assert ledger() == []


def test_a_used_up_youtube_quota_does_not_blame_the_key(studio, web):
    quota = {"error": {"errors": [{"reason": "quotaExceeded"}]}}
    web.on("GET", f"{YT_API}/videos", httpx.Response(403, json=quota))
    assert code(ingest(studio)) == "quota"


def test_no_sound_was_measured_so_no_bars_are_drawn(studio, work):
    video_id = ingest(studio).json()["video_id"]
    work()
    assert studio.get(f"/api/videos/{video_id}").json()["waveform"] is None


# Limits, visibility and length ---------------------------------------------------------------------


def long_winded(request):
    """A model that rambles: every transcript window is cut off at the most it was allowed to write."""
    from fakes import gemini_reply
    from world import gemini

    body = json.loads(request.content)
    if "segments" not in body["generationConfig"]["responseJsonSchema"]["properties"]:
        return gemini(request)
    allowed = body["generationConfig"]["maxOutputTokens"]
    return gemini_reply({}, tokens_in=54_240, tokens_out=allowed, finish="MAX_TOKENS")


def held_and_spent():
    with read_session() as session:
        rows = session.scalars(select(UsageLedger).where(UsageLedger.endpoint != "x")).all()
        return [(r.estimated_micro_usd, r.actual_micro_usd) for r in rows]


def test_gemini_windows_never_cost_more_than_was_reserved(studio, web, work):
    web.on("GET", f"{YT_API}/videos", video_item(duration="PT1H"))
    web.on("POST", GEMINI, long_winded)
    made = ingest(studio, engine="gemini").json()
    work()
    assert studio.get(f"/api/jobs/{made['job_id']}").json()["error_code"] == "too_long"
    [(held, spent)] = held_and_spent()
    assert 3 * 54_240 * 0.3 < spent <= held

    # Two windows kept, one missing: its retry stays inside what the retry reserved as well.
    with write_session() as session:
        made_window = {"language": "en", "segments": [{"start": "00:01", "text": "Hello."}]}
        job = session.get(Job, made["job_id"])
        job.provider_state = {"windows": {"0": made_window, "1": made_window}, "of": 3}
    assert studio.post(f"/api/jobs/{made['job_id']}/retry", json={}).status_code == 202
    work()
    held, spent = held_and_spent()[-1]
    assert 0 < spent <= held


UNLISTED = video_item(status__privacyStatus="unlisted")


def test_a_video_that_became_unlisted_is_not_sent_to_a_model_again(studio, web, work, monkeypatch):
    video_id = ingest(studio).json()["video_id"]
    work()
    web.on("GET", f"{YT_API}/videos", UNLISTED)
    a_month_later(monkeypatch)
    before = len(web.calls(GEMINI))
    reply = studio.post(f"/api/videos/{video_id}/transcribe", json={"engine": "gemini"})
    work()
    assert (reply.status_code, code(reply)) == (422, "unlisted")
    assert len(web.calls(GEMINI)) == before
    assert studio.get(f"/api/videos/{video_id}").json()["transcript"]  # what was read stays


def test_retrying_an_old_job_checks_the_video_is_still_public(studio, web, work):
    web.on("POST", GEMINI, httpx.Response(500))
    made = ingest(studio, engine="gemini").json()
    work()
    web.on("GET", f"{YT_API}/videos", UNLISTED)
    before = len(web.calls(GEMINI))
    assert code(studio.post(f"/api/jobs/{made['job_id']}/retry", json={})) == "unlisted"
    work()
    assert len(web.calls(GEMINI)) == before


def test_without_a_youtube_key_an_unlisted_link_never_reaches_gemini(
    keyless, web, clips, monkeypatch
):
    info = {"title": "T", "duration": 911, "availability": "unlisted"}
    fake_downloads(monkeypatch, clips, metadata=info)
    assert code(ingest(keyless)) == "unlisted"
    assert web.calls(GEMINI) == []


@pytest.mark.parametrize("again", ["transcribe", "retry"])
def test_a_length_that_expired_is_looked_up_before_anything_is_paid(
    studio, web, work, monkeypatch, again
):
    web.on("GET", f"{YT_API}/videos", video_item(duration="PT20M"))
    web.on("POST", GEMINI, httpx.Response(500))
    made = ingest(studio, engine="gemini").json()
    work()
    web.on("GET", f"{YT_API}/videos", httpx.Response(500))
    a_month_later(monkeypatch)
    path = (
        f"/api/videos/{made['video_id']}/transcribe"
        if again == "transcribe"
        else f"/api/jobs/{made['job_id']}/retry"
    )
    body = {"engine": "gemini"} if again == "transcribe" else {}
    before = len(web.calls(GEMINI))
    assert studio.post(path, json=body).status_code == 502  # the length can't be learned now
    work()
    assert len(web.calls(GEMINI)) == before

    from world import gemini

    web.on("GET", f"{YT_API}/videos", video_item(duration="PT20M"))
    web.on("POST", GEMINI, gemini)
    assert studio.post(path, json=body).status_code == 202
    work()
    clip = web.body(GEMINI, before)["contents"][0]["parts"][0]["videoMetadata"]
    assert (clip["startOffset"], clip["endOffset"]) == ("0s", "1200s")


def test_an_overview_written_later_settles_the_failed_reading(studio, web, work):
    from world import gemini

    def no_overview(request):
        fields = json.loads(request.content)["generationConfig"]["responseJsonSchema"]["properties"]
        return httpx.Response(500) if "chapters" in fields else gemini(request)

    web.on("POST", GEMINI, no_overview)
    video_id = ingest(studio).json()["video_id"]
    work()
    video = studio.get(f"/api/videos/{video_id}").json()
    assert (video["status"], video["job"]["status"], video["summary"]) == ("ready", "failed", None)

    web.on("POST", GEMINI, gemini)
    studio.post(f"/api/videos/{video_id}/analyze", json={"kind": "summary"})
    video = studio.get(f"/api/videos/{video_id}").json()
    assert video["summary"] and video["insights"]
    assert (video["job"]["status"], video["job"]["error_code"]) == ("done", None)
    assert video["error_code"] is None
    with read_session() as session:  # an open page hears about it
        last = session.scalar(select(JobEvent).order_by(JobEvent.id.desc()))
        assert last.payload["status"] == "done"


def test_an_overview_does_not_hide_that_reading_again_failed(studio, web, work):
    from world import gemini

    video_id = ingest(studio).json()["video_id"]
    work()
    web.on("POST", GEMINI, httpx.Response(500))
    again = studio.post(f"/api/videos/{video_id}/transcribe", json={"engine": "gemini"}).json()
    work()
    web.on("POST", GEMINI, gemini)
    studio.post(f"/api/videos/{video_id}/analyze", json={"kind": "summary", "regenerate": True})
    assert studio.get(f"/api/jobs/{again['job_id']}").json()["status"] == "failed"


def test_x_video_without_duration_is_refused(studio, monkeypatch):
    from lucid_core import ytdlp

    monkeypatch.setattr(
        ytdlp, "metadata", lambda *_: {"title": "No len", "uploader": "x", "duration": 0}
    )
    est = studio.post("/api/videos/estimate", json={"url": X_URL})
    assert (est.status_code, code(est)) == (422, "not_ready")
    reply = ingest(studio, X_URL)
    assert (reply.status_code, reply.json()["job_id"]) == (202, None)
    assert studio.get(f"/api/videos/{reply.json()['video_id']}").json()["error_code"] == "not_ready"


def test_active_sarvam_job_timeout_does_not_fall_back_to_captions(studio, web, work, monkeypatch):
    from lucid_core import ytdlp

    video_id = ingest(studio).json()["video_id"]
    work()
    batch = SarvamBatch(web)
    monkeypatch.setattr(transcribe, "SARVAM_GIVE_UP_SEC", -1)
    batch.on_status = lambda: setattr(batch, "state", "Running" if batch.started else "Accepted")
    monkeypatch.setattr(ytdlp, "captions", lambda *_: ("en", '{"events":[]}'))
    with write_session() as session:
        user_id = session.get(Video, video_id).user_id
        job = Job(
            user_id=user_id,
            video_id=video_id,
            kind="transcribe",
            status="queued",
            params={"engines": ["sarvam", "captions"], "model_id": "gemini:gemini-3.5-flash-lite"},
            estimated_micro_usd=50_000,
        )
        session.add(job)
        session.flush()
        job_id = job.id
    work()
    got = studio.get(f"/api/jobs/{job_id}").json()
    assert (got["status"], got["error_code"]) == ("failed", "provider_timeout")


def test_sarvam_404_status_clears_checkpoint(studio, web, work, monkeypatch):
    video_id = ingest(studio).json()["video_id"]
    work()
    batch = SarvamBatch(web)
    monkeypatch.setattr(transcribe, "SARVAM_GIVE_UP_SEC", -1)
    batch.on_status = lambda: setattr(batch, "state", "Running" if batch.started else "Accepted")
    made = studio.post(f"/api/videos/{video_id}/transcribe", json={"engine": "sarvam"}).json()
    work()
    with read_session() as session:
        provider_job_id = session.get(Job, made["job_id"]).provider_job_id
        assert provider_job_id
    web.on("GET", f"{transcribe.SARVAM_BATCH}/{provider_job_id}/status", httpx.Response(404))
    studio.post(f"/api/jobs/{made['job_id']}/retry", json={})
    work()
    with read_session() as session:
        assert session.get(Job, made["job_id"]).provider_job_id is None


def test_expire_metadata_retries_temporary_error_and_handles_bad_oembed(studio, web):
    from lucid_core import youtube
    from lucid_core.models import now

    video_id = ingest(studio).json()["video_id"]
    with write_session() as session:
        session.get(Video, video_id).metadata_expires_at = 1
    web.on("GET", f"{YT_API}/videos", httpx.Response(503))
    web.on("GET", youtube.OEMBED, httpx.Response(200, text="<html>not json</html>"))
    assert youtube.oembed(YT_URL) is None
    pipeline.prune()
    with read_session() as session:
        video = session.get(Video, video_id)
        assert video.title == "YouTube video"
        assert video.metadata_expires_at and video.metadata_expires_at > now() + 3000

    with write_session() as session:
        session.get(Video, video_id).metadata_expires_at = 1
    web.on("GET", f"{YT_API}/videos", httpx.Response(200, json={"items": []}))
    pipeline.prune()
    with read_session() as session:
        assert session.get(Video, video_id).metadata_expires_at is None


def test_a_saved_copy_is_listened_to_however_its_words_were_read(
    studio, web, work, clips, monkeypatch
):
    """Captions never open the file, but its pauses and waveform still come from the sound."""
    from lucid_core import ytdlp

    events = [
        {"tStartMs": at * 1000, "dDurationMs": 900, "segs": [{"utf8": f"word{at}"}]}
        for at in range(6)
    ]
    monkeypatch.setattr(ytdlp, "captions", lambda *_: ("en", json.dumps({"events": events})))
    web.on("GET", f"{YT_API}/videos", video_item(status__embeddable=False))
    video_id = ingest(studio, engine="captions").json()["video_id"]
    work()
    video = studio.get(f"/api/videos/{video_id}").json()
    assert (video["status"], video["transcript"]["engine"]) == ("ready", "captions")
    assert video["silence_map"]["source"] == "vad" and video["waveform"]["source"] == "audio"


def test_refreshing_the_title_keeps_the_handle_that_presets_match_on(studio, web):
    video_id = ingest(studio).json()["video_id"]
    with write_session() as session:
        video = session.get(Video, video_id)
        video.metadata_expires_at, video.channel_handle = 1, "@channel"
    web.on("GET", f"{YT_API}/videos", video_item("A new title"))
    pipeline.prune()
    with read_session() as session:
        video = session.get(Video, video_id)
        assert (video.title, video.channel_handle) == ("A new title", "@channel")
