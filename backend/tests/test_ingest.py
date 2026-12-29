import time

import httpx
import pytest
from sqlalchemy import func, select
from world import (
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
from lucid_core.models import Analysis, CommentsCache, Job, JobEvent, UsageLedger, Video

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


def test_tamil_talk_goes_to_sarvam_once_and_stays_tamil(studio, web, work):
    web.on("GET", f"{YT_API}/videos", video_item("Thiruppavai pasuram 11"))
    batch = SarvamBatch(web)
    video_id = ingest(studio).json()["video_id"]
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


def test_blocked_download_falls_back_to_gemini(studio, web, work, clips, monkeypatch):
    web.on("GET", f"{YT_API}/videos", video_item("Thiruppavai pasuram 11"))
    fake_downloads(monkeypatch, clips, blocked=True)
    video_id = ingest(studio).json()["video_id"]
    work()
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


def test_silence_is_explained(studio, web, work):
    from fakes import gemini_reply

    web.on("POST", GEMINI, gemini_reply({"language": "en", "segments": []}))
    video_id = ingest(studio).json()["video_id"]
    work()
    assert studio.get(f"/api/videos/{video_id}").json()["error_code"] == "no_speech"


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
    video_id = ingest(studio).json()["video_id"]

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
    made = ingest(studio).json()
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


def test_youtube_api_data_is_gone_after_31_days(studio, web, work, monkeypatch):
    video_id = ingest(studio).json()["video_id"]
    work()
    pipeline.prune()
    assert studio.get(f"/api/videos/{video_id}").json()["title"] == "Machine learning talk"

    later = int(time.time()) + 31 * 86400
    monkeypatch.setattr(pipeline, "now", lambda: later)
    pipeline.prune()
    with read_session() as session:
        assert session.scalar(select(func.count()).select_from(CommentsCache)) == 0
        assert not session.scalars(select(Analysis).where(Analysis.kind == "comments")).all()
        video = session.get(Video, video_id)
        assert (video.title, video.description, video.metadata_expires_at) == (
            "oEmbed title",
            "",
            None,
        )
    assert studio.get(f"/api/videos/{video_id}").json()["transcript"]  # our own work stays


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
