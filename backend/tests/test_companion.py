"""Text features: spans, scripts, answers, and the cost gate on every paid route."""

import httpx
import pytest
from fakes import GEMINI, gemini_reply
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import select
from world import YT_URL, fake_downloads, gemini, open_world

from lucid_core import analysis
from lucid_core.db import read_session, write_session
from lucid_core.models import Job, Transcript, UsageLedger, Video


@pytest.fixture
def studio(keys, web, clips, monkeypatch, request):
    open_world(web)
    fake_downloads(monkeypatch, clips)
    return request.getfixturevalue("api")


@pytest.fixture
def video_id(studio, work):
    made = studio.post("/api/videos/ingest", json={"url": YT_URL}).json()
    work()
    return made["video_id"]


def code(reply):
    return reply.json()["detail"]["code"]


def test_marks_become_spans_and_emoji_go():
    assert analysis.spans("🔥 Give [[first]], as {{கொடை}} says") == [
        {"text": "Give ", "kind": "plain"},
        {"text": "first", "kind": "key"},
        {"text": ", as ", "kind": "plain"},
        {"text": "கொடை", "kind": "quote"},
        {"text": " says", "kind": "plain"},
    ]


def test_joiners_inside_indic_words_survive():
    word = "क्‍ष"  # has a zero-width joiner
    assert analysis.clean(f"👩‍🏫 {word}") == word


@given(st.text(alphabet="ab []{}த", max_size=60))
def test_spans_never_leak_marks_or_lose_words(text):
    joined = "".join(s["text"] for s in analysis.spans(text))
    assert not any(mark in joined for mark in ("[[", "]]", "{{", "}}"))
    assert joined.count("a") == text.count("a") and joined.count("த") == text.count("த")


def test_times_snap_to_the_line_that_contains_them():
    starts = [0.0, 12.4, 60.0]
    assert [analysis.snap(t, starts) for t in (0, 11, 12, 30, 9999)] == [0, 0, 12, 12, 60]


def test_other_style_is_made_once_then_reused(studio, web, video_id):
    before = len(web.calls(GEMINI))
    body = {"kind": "insights", "style": "study"}
    first = studio.post(f"/api/videos/{video_id}/analyze", json=body).json()
    assert first["insights"]["groups"][0]["heading"] == "Generosity"
    studio.post(f"/api/videos/{video_id}/analyze", json=body)
    assert len(web.calls(GEMINI)) == before + 1
    studio.post(f"/api/videos/{video_id}/analyze", json=body | {"focus": "cows only"})
    assert len(web.calls(GEMINI)) == before + 2
    assert "cows only" in web.body(GEMINI)["contents"][0]["parts"][0]["text"]
    studio.post(f"/api/videos/{video_id}/analyze", json=body | {"regenerate": True})
    assert len(web.calls(GEMINI)) == before + 3


def test_scripts_are_written_once_and_reset_with_the_language(studio, web, video_id):
    def ask():
        return studio.post(f"/api/videos/{video_id}/transcript/script", json={"script": "native"})

    assert code(ask()) == "not_indic"
    patched = studio.patch(f"/api/videos/{video_id}", json={"native_lang": "ta"}).json()
    assert (patched["indic_mode"], patched["indic_override"]) == (True, True)
    lines = ask().json()["lines"]
    assert len(lines) == len(patched["transcript"]["segments"]) and lines[0].startswith("வரி")
    before = len(web.calls(GEMINI))
    ask()
    assert len(web.calls(GEMINI)) == before
    studio.patch(f"/api/videos/{video_id}", json={"native_lang": "sa"})
    ask()
    assert len(web.calls(GEMINI)) == before + 1


def test_language_choice_is_remembered_for_the_channel(studio, video_id, web, work):
    from world import YT_API, video_item

    studio.patch(f"/api/videos/{video_id}", json={"native_lang": "ta", "keyterms": ["Andal"]})
    web.on("GET", f"{YT_API}/videos", video_item("Another plain title"))
    made = studio.post("/api/videos/ingest", json={"url": "https://youtu.be/kRVveygyTfw"}).json()
    with read_session() as session:
        assert session.get(Video, made["video_id"]).native_lang == "ta"
        assert "sarvam" in session.get(Job, made["job_id"]).params["engines"][:2]


def test_a_model_that_drops_lines_is_not_saved(studio, web, video_id):
    studio.patch(f"/api/videos/{video_id}", json={"native_lang": "ta"})
    web.on("POST", GEMINI, gemini_reply({"lines": []}))
    reply = studio.post(f"/api/videos/{video_id}/transcript/script", json={"script": "native"})
    assert (reply.status_code, code(reply)) == (502, "bad_answer")
    assert list(studio.get(f"/api/videos/{video_id}").json()["transcript"]["scripts"]) == [
        "codemix"
    ]


def six_long_lines(video_id):
    lines = ["word " * 100] * 6
    with write_session() as session:
        row = session.get(Transcript, video_id)
        row.scripts = {"codemix": [line.strip() for line in lines]}
        row.segments = [{"start": i, "end": i + 1} for i in range(6)]


def test_script_retries_stay_inside_the_monthly_cap(studio, web, video_id):
    """The model skips a line, and there is room for one full answer but not for a second."""
    from lucid_core import budget
    from lucid_core.config import get_settings
    from lucid_core.llm import MODELS

    studio.patch(f"/api/videos/{video_id}", json={"native_lang": "ta"})
    six_long_lines(video_id)
    with read_session() as session:
        texts = session.get(Transcript, video_id).scripts["codemix"]
        spent = budget.month_spend(session, session.get(Video, video_id).user_id)
    replies = iter([5, 6])
    web.on("POST", GEMINI, lambda _r: gemini_reply({"lines": ["வரி"] * next(replies)}, 1000, 2000))
    before = len(web.calls(GEMINI))
    first_try = analysis.estimate_script(MODELS[0], texts, "native", "ta")
    get_settings().monthly_cost_cap_micro_usd = spent + first_try
    ask = lambda: studio.post(  # noqa: E731
        f"/api/videos/{video_id}/transcript/script", json={"script": "native"}
    )
    assert code(ask()) == "over_cap"
    assert len(web.calls(GEMINI)) == before + 1
    with read_session() as session:
        rows = [
            r for r in session.scalars(select(UsageLedger)) if r.endpoint == "transcript/script"
        ]
        assert [(r.status, r.actual_micro_usd) for r in rows] == [("settled", 5_300)]

    get_settings().monthly_cost_cap_micro_usd = 15_000_000
    replies = iter([5, 6])
    assert len(ask().json()["lines"]) == 6


def test_script_finished_after_the_language_changed_is_not_kept(studio, web, video_id):
    studio.patch(f"/api/videos/{video_id}", json={"native_lang": "ta"})

    def switch_then_answer(request):
        studio.patch(f"/api/videos/{video_id}", json={"native_lang": "hi"})
        return gemini(request)

    web.on("POST", GEMINI, switch_then_answer)
    reply = studio.post(f"/api/videos/{video_id}/transcript/script", json={"script": "native"})
    assert (reply.status_code, code(reply)) == (409, "changed")
    saved = studio.get(f"/api/videos/{video_id}").json()
    assert saved["native_lang"] == "hi" and "native" not in saved["transcript"]["scripts"]


BROKEN = {
    "invalid JSON": {"content": {"parts": [{"text": "{oops"}]}, "finishReason": "STOP"},
    "cut off": {"content": {"parts": [{"text": "{"}]}, "finishReason": "MAX_TOKENS"},
    "refused": {"finishReason": "SAFETY"},
}


@pytest.mark.parametrize("candidate", BROKEN.values(), ids=BROKEN)
def test_an_unusable_answer_is_still_paid_for(studio, web, video_id, candidate):
    usage = {"promptTokenCount": 1000, "candidatesTokenCount": 100}
    web.on("POST", GEMINI, {"candidates": [candidate], "usageMetadata": usage})
    assert studio.post(f"/api/videos/{video_id}/ask", json={"question": "Why?"}).status_code == 502
    with read_session() as session:
        rows = {r.endpoint: r for r in session.scalars(select(UsageLedger))}
    assert (rows["ask"].status, rows["ask"].actual_micro_usd) == ("settled", 550)


def points(*texts):
    made = [{"text": t, "start": 0, "question": "Q?"} for t in texts]
    return {"groups": [{"heading": "H", "points": made}]}


def marked(insights):
    return [
        sum(s["kind"] != "plain" for s in p["spans"])
        for g in insights["groups"]
        for p in g["points"]
    ]


def test_every_point_gets_two_to_four_highlights(studio, web, video_id):
    few, many = "The [[herd]] feeds others first.", "[[a]] [[b]] [[c]] {{d}} [[e]] end"
    asked = []

    def reply(request):
        import json

        body = json.loads(request.content)
        if "groups" in body["generationConfig"]["responseJsonSchema"]["properties"]:
            return gemini_reply(points(few, many, "One [[two]] {{three}}."))
        asked.append(body["contents"][0]["parts"][0]["text"])
        return gemini_reply({"texts": ["The [[herd]] feeds [[others first]]."]})

    web.on("POST", GEMINI, reply)
    body = {"kind": "insights", "style": "study"}
    made = studio.post(f"/api/videos/{video_id}/analyze", json=body).json()["insights"]
    assert marked(made) == [2, 4, 2]
    assert len(asked) == 1 and "end" not in asked[0]  # only the point that needed it


@pytest.mark.parametrize(
    "answer",
    [
        {"texts": ["The [[herd]] eats [[everything]]."]},  # changed the words
        {"texts": []},
        {"nonsense": 1},
    ],
)
def test_highlight_repair_never_changes_the_words(studio, web, video_id, answer):
    replies = iter([gemini_reply(points("The [[herd]] feeds others first.")), gemini_reply(answer)])
    web.on("POST", GEMINI, lambda _r: next(replies))
    body = {"kind": "insights", "style": "study"}
    made = studio.post(f"/api/videos/{video_id}/analyze", json=body).json()["insights"]
    [point] = made["groups"][0]["points"]
    assert "".join(s["text"] for s in point["spans"]) == "The herd feeds others first."


def test_homepage_samples_have_two_to_four_highlights_per_point():
    from lucid_api.routers.showcase import showcase_data

    counts = [n for v in showcase_data() for made in v["insights"].values() for n in marked(made)]
    assert len(counts) > 60 and all(2 <= n <= 4 for n in counts)


SHOWN = "/api/showcase/R3No-fFeiKs/comments"


def test_homepage_comments_have_a_summary_made_once(studio, web, monkeypatch):
    from lucid_api.routers import showcase

    monkeypatch.setattr(showcase, "_failed_at", {})
    first = studio.get(SHOWN).json()
    assert (first["status"], first["tldr"]) == ("ok", "Viewers loved it.")
    before = len(web.calls(GEMINI))
    assert studio.get(SHOWN).json()["tldr"] == "Viewers loved it."
    assert len(web.calls(GEMINI)) == before
    with read_session() as session:
        rows = [(r.endpoint, r.status) for r in session.scalars(select(UsageLedger))]
    assert rows == [("showcase", "settled")]


def test_homepage_reuses_the_librarys_comment_summary(studio, web, video_id, monkeypatch):
    before = len(web.calls(GEMINI))
    assert studio.get(SHOWN).json()["tldr"] == "Viewers loved it."
    assert len(web.calls(GEMINI)) == before


def test_homepage_comments_survive_a_failed_summary(studio, web, monkeypatch):
    from lucid_api.routers import showcase

    monkeypatch.setattr(showcase, "_failed_at", {})
    web.on("POST", GEMINI, httpx.Response(500))
    for _visit in range(2):
        reply = studio.get(SHOWN).json()
        assert (reply["status"], reply["tldr"], len(reply["comments"])) == ("ok", None, 1)
    assert len(web.calls(GEMINI)) == 1  # the second visitor doesn't try again


def test_library_search_says_which_script_matched(studio, video_id):
    studio.patch(f"/api/videos/{video_id}", json={"native_lang": "ta"})
    studio.post(f"/api/videos/{video_id}/transcript/script", json={"script": "native"})

    def found(words):
        return [
            (v["match"], v["match_script"])
            for v in studio.get("/api/videos", params={"q": words}).json()
        ]

    assert found("வரி") == [("வரி 0", "native")]
    assert found("calves")[0][1] == "codemix"
    # Without a language the page has no script switcher, so other scripts can't be opened.
    studio.post(f"/api/videos/{video_id}/transcript/script", json={"script": "english"})
    studio.patch(f"/api/videos/{video_id}", json={"native_lang": None})
    assert found("வரி") == []


def test_answers_cite_real_moments(studio, web, video_id):
    reply = studio.post(f"/api/videos/{video_id}/ask", json={"question": "Who eats first?"}).json()
    assert reply["answer"] == "The calves eat first [00:00]."
    assert reply["citations"][0]["sec"] == 0 and "calves" in reply["citations"][0]["snippet"]


@pytest.mark.parametrize(
    "raw",
    [
        {"answered": True, "answer": "It rained."},
        {"answered": True, "answer": "It rained [99999]."},
        {"answered": False, "answer": "No idea [0]."},
    ],
)
def test_ungrounded_answers_are_withheld(studio, web, video_id, raw):
    web.on("POST", GEMINI, gemini_reply(raw))
    reply = studio.post(f"/api/videos/{video_id}/ask", json={"question": "Did it rain?"}).json()
    assert reply == {"answer": "The talk doesn't cover that.", "citations": []}


@pytest.mark.parametrize("words", ["calves", "lcom", "ws", "MACHINE", "Channel"])
def test_library_search_finds_words_in_titles_and_speech(studio, video_id, words):
    assert [v["id"] for v in studio.get("/api/videos", params={"q": words}).json()] == [video_id]


@pytest.mark.parametrize("words", ["zebra", '"', "%", "a OR b", "zz"])
def test_library_search_handles_no_match_and_odd_characters(studio, video_id, words):
    reply = studio.get("/api/videos", params={"q": words})
    assert (reply.status_code, reply.json()) == (200, [])


# The cap applies to every route that can spend --------------------------------------------------


@pytest.fixture
def at_the_cap(studio, video_id):
    """A ready Tamil video, one failed job to retry, and the whole month's budget spent."""
    from lucid_core.budget import month_key

    studio.patch(f"/api/videos/{video_id}", json={"native_lang": "ta"})
    with write_session() as session:
        user_id = session.get(Video, video_id).user_id
        job = session.scalar(select(Job))
        job.status, job.actual_micro_usd, job.estimated_micro_usd = "failed", 0, 9_000
        session.add(
            UsageLedger(
                user_id=user_id, endpoint="x", provider="x", status="settled", month_ym=month_key(),
                estimated_micro_usd=15_000_000, actual_micro_usd=15_000_000,
            )
        )  # fmt: skip
        return video_id, job.id


PAID = {
    "ingest": ("/api/videos/ingest", {"url": YT_URL, "force": True}),
    "transcribe": ("/api/videos/{video}/transcribe", {}),
    "analyze": ("/api/videos/{video}/analyze", {"style": "study"}),
    "script": ("/api/videos/{video}/transcript/script", {"script": "english"}),
    "ask": ("/api/videos/{video}/ask", {"question": "Who eats first?"}),
    "retry": ("/api/jobs/{job}/retry", {}),
}


@pytest.mark.parametrize("route", PAID)
def test_every_paid_route_stops_at_the_monthly_cap(studio, web, at_the_cap, route):
    video, job = at_the_cap
    path, body = PAID[route]
    before = len(web.calls(GEMINI))
    reply = studio.post(path.format(video=video, job=job), json=body)
    assert (reply.status_code, code(reply)) == (402, "over_cap")
    assert len(web.calls(GEMINI)) == before
    # Agreeing to a price doesn't lift the cap.
    reply = studio.post(
        path.format(video=video, job=job), json=body | {"confirmed_max_micro_usd": 10**9}
    )
    assert reply.status_code == 402


@pytest.mark.parametrize("route", PAID)
def test_every_paid_route_asks_above_the_threshold(studio, video_id, route):
    from lucid_core.config import get_settings

    studio.patch(f"/api/videos/{video_id}", json={"native_lang": "ta"})
    with write_session() as session:
        job = session.scalar(select(Job))
        job.status, job.actual_micro_usd = "failed", 0
    get_settings().confirm_cost_threshold_micro_usd = 100
    path, body = PAID[route]
    reply = studio.post(path.format(video=video_id, job=job.id), json=body)
    assert (reply.status_code, code(reply)) == (409, "needs_confirmation")
    agreed = {"confirmed_max_micro_usd": reply.json()["detail"]["estimated_micro_usd"]}
    assert studio.post(path.format(video=video_id, job=job.id), json=body | agreed).status_code in (
        200,
        202,
    )


def test_failed_call_releases_its_reservation(studio, web, video_id):
    web.on("POST", GEMINI, httpx.Response(500))
    assert studio.post(f"/api/videos/{video_id}/ask", json={"question": "Why?"}).status_code == 502
    with read_session() as session:
        rows = {r.endpoint: r.status for r in session.scalars(select(UsageLedger))}
    assert rows["ask"] == "released"
    web.on("POST", GEMINI, gemini)


def test_other_peoples_videos_do_not_exist(studio, video_id):
    from lucid_core.models import User

    with write_session() as session:
        other = User(email="other@example.test", password_hash="x")
        session.add(other)
        session.flush()
        session.get(Video, video_id).user_id = other.id
    assert studio.get("/api/videos").json() == []
    assert studio.get(f"/api/videos/{video_id}").status_code == 404
    assert studio.delete(f"/api/videos/{video_id}").status_code == 404
    assert studio.post(f"/api/videos/{video_id}/ask", json={"question": "Who?"}).status_code == 404


def test_deleting_a_video_removes_its_files_and_text(studio, video_id):
    assert studio.delete(f"/api/videos/{video_id}").status_code == 204
    assert studio.get("/api/videos", params={"q": "calves"}).json() == []


def test_html_headers_and_app_routes(anon, settings):
    from lucid_core.config import get_settings

    dist = get_settings().web_dist_dir
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>Lucid</title>")
    (dist / "assets/app.js").write_text("1")
    for path in ("/", "/app/v/abc?tab=summary", "/login", "/index.html"):
        page = anon.get(path)
        assert page.status_code == 200 and "Lucid" in page.text
        assert page.headers["cache-control"] == "no-cache, no-transform"
        csp = page.headers["content-security-policy"]
        assert "script-src 'self' https://www.youtube.com https://s.ytimg.com" in csp
        assert "frame-ancestors 'none'" in csp and "unsafe-eval" not in csp
    assert "immutable" in anon.get("/assets/app.js").headers["cache-control"]
    assert anon.get("/api/nope").status_code == 404
    assert anon.get("/%2e%2e/lucid.db").text == page.text
