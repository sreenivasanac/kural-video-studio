"""Video, then channel, then the person's defaults."""

import json

import pytest
from hypothesis import given
from hypothesis import strategies as st
from paced import add_transcript, add_video, owner
from sqlalchemy.orm import Session

from lucid_core import settings_resolver
from lucid_core.db import read_session, write_session
from lucid_core.models import Base, ChannelPreset, Job, User, UserSettings, Video

FIELDS = {
    "pause_threshold_sec": st.sampled_from([0.2, 0.3, 0.4]),
    "kept_breath_sec": st.sampled_from([0.1, 0.15, 0.2]),
    "speech_speed": st.sampled_from([1.0, 1.25, 1.5]),
    "silence_speed": st.sampled_from([1.5, 2.5, 4.0]),
    "keep_music": st.booleans(),
}
some = st.fixed_dictionaries({}, optional=FIELDS)


@given(person=some, channel=some, video=some)
def test_every_field_comes_from_the_nearest_level_that_sets_it(person, channel, video):
    from sqlalchemy import create_engine

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(User(id="u", email="e", password_hash="x"))
        session.add(UserSettings(user_id="u", pacing=person))
        session.add(ChannelPreset(user_id="u", channel="@talks", pacing=channel))
        session.flush()
        found = settings_resolver.resolve(session, "u", "Talks", "@talks", video).pacing
    builtin = {"pause_threshold_sec": 0.3, "kept_breath_sec": 0.15, "speech_speed": 1.25,
               "silence_speed": 2.5, "keep_music": True}  # fmt: skip
    for name in FIELDS:
        levels = [level[name] for level in (video, channel, person, builtin) if name in level]
        assert getattr(found, name) == levels[0]


PRESET = {"name": "Vedanta talks", "handle": "@vedantany", "native_lang": "sa", "keyterms": ["drashta"],
          "focus": "Explain Sanskrit", "model_id": None, "engine": "captions"}  # fmt: skip


def pacing(speed):
    return {"pause_threshold_sec": 0.4, "kept_breath_sec": 0.2, "speech_speed": speed,
            "silence_speed": 2, "keep_music": True}  # fmt: skip


def test_a_change_to_one_video_survives_a_reload_and_touches_nothing_else(api):
    api.patch("/api/settings", json={"pacing": pacing(1.1)})
    api.post("/api/presets", json={**PRESET, "pacing": pacing(1.2)})
    mine = add_video("a", channel_handle="@VedantaNY")
    sibling = add_video("b", channel_handle="@vedantany")
    other = add_video("c", channel="Someone else")
    api.patch(f"/api/videos/{mine}/overrides", json={"speech_speed": 1.7, "focus": "Verses only"})

    view = lambda v: api.get(f"/api/videos/{v}").json()  # noqa: E731
    assert view(mine)["effective_pacing"]["speech_speed"] == 1.7
    assert view(mine)["effective_pacing"]["pause_threshold_sec"] == 0.4
    assert view(mine)["overrides"] == {
        "pause_threshold_sec": None, "kept_breath_sec": None, "speech_speed": 1.7, "silence_speed": None,
        "keep_music": None, "chapter_start_sec": None, "chapter_end_sec": None, "focus": "Verses only",
    }  # fmt: skip
    assert view(sibling)["effective_pacing"]["speech_speed"] == 1.2
    assert view(sibling)["based_on"] == "your Vedanta talks preset"
    assert view(other)["effective_pacing"]["speech_speed"] == 1.1
    assert view(other)["based_on"] == "your default pacing"

    api.patch(f"/api/videos/{mine}/overrides", json={"speech_speed": None})
    assert (view(mine)["effective_pacing"]["speech_speed"], view(mine)["overrides"]["focus"]) == (
        1.2,
        "Verses only",
    )
    api.patch(f"/api/videos/{mine}/overrides", json=None)
    assert view(mine)["overrides"]["focus"] is None
    assert api.get("/api/settings").json()["pacing"]["speech_speed"] == 1.1


@pytest.mark.parametrize(
    ("body", "status"),
    [({"speech_speed": 2.1}, 422), ({"pause_threshold_sec": 0.1}, 422),
     ({"chapter_start_sec": 90, "chapter_end_sec": 60}, 422), ({"chapter_start_sec": 5}, 200)],
)  # fmt: skip
def test_overrides_are_checked(api, body, status):
    assert api.patch(f"/api/videos/{add_video()}/overrides", json=body).status_code == status


def test_the_exact_channel_beats_a_pattern(api):
    for handle, speed in [("*ved*", 1.3), ("*vedanta*", 1.4), ("Vedanta Society", 1.5)]:
        reply = api.post("/api/presets", json={**PRESET, "handle": handle, "pacing": pacing(speed)})
        assert reply.status_code == 201
    speed = lambda video: api.get(f"/api/videos/{video}").json()["effective_pacing"]["speech_speed"]  # noqa: E731
    assert speed(add_video("exact")) == 1.5
    assert speed(add_video("pattern", channel="New Vedanta Talks")) == 1.4
    assert speed(add_video("neither", channel="Physics")) == 1.25


def test_presets_can_be_listed_changed_and_removed(api):
    made = api.post("/api/presets", json=PRESET).json()
    assert made["pacing"] is None and made["handle"] == "@vedantany"
    twice = api.post("/api/presets", json={**PRESET, "handle": "@VEDANTANY"})
    assert (twice.status_code, twice.json()["detail"]["code"]) == (409, "duplicate")
    assert api.post("/api/presets", json={**PRESET, "handle": "*"}).status_code == 422
    changed = api.patch(f"/api/presets/{made['id']}", json={**PRESET, "name": "Advaita"}).json()
    assert api.get("/api/presets").json() == [changed] and changed["name"] == "Advaita"
    assert api.delete(f"/api/presets/{made['id']}").status_code == 204
    assert api.get("/api/presets").json() == []
    assert api.delete(f"/api/presets/{made['id']}").status_code == 404


def test_correcting_the_language_keeps_a_channels_pacing(api):
    api.post("/api/presets", json={**PRESET, "handle": "*society*", "pacing": pacing(1.6)})
    video = add_video()
    api.patch(f"/api/videos/{video}", json={"native_lang": "ta"})
    assert api.get(f"/api/videos/{video}").json()["effective_pacing"]["speech_speed"] == 1.6
    assert [(p["handle"], p["native_lang"]) for p in api.get("/api/presets").json()] == [
        ("Vedanta Society", "ta"), ("*society*", "sa"),
    ]  # fmt: skip


LIMITS = {
    "confirm_micro_usd": 100_000,
    "per_job_micro_usd": 9_000_000,
    "monthly_micro_usd": 50_000_000,
}


def test_your_own_computer_lets_you_set_any_limit(api):
    saved = api.patch("/api/settings", json={"limits": LIMITS}).json()
    assert (saved["limits"], saved["ceilings"]) == (LIMITS, None)
    assert (saved["cap_micro_usd"], saved["confirm_above_micro_usd"]) == (50_000_000, 100_000)


def test_a_hosted_server_keeps_its_ceiling(api):
    from lucid_core import budget
    from lucid_core.config import get_settings
    from lucid_core.errors import LucidError

    with write_session() as session:  # saved while the server allowed more
        session.add(UserSettings(user_id=owner(), limits=LIMITS))
    get_settings().deployment_mode = "hosted"
    shown = api.get("/api/settings").json()
    assert shown["limits"] == {"confirm_micro_usd": 100_000, "per_job_micro_usd": 5_000_000,
                               "monthly_micro_usd": 15_000_000}  # fmt: skip
    assert shown["ceilings"]["monthly_micro_usd"] == 15_000_000
    refused = api.patch("/api/settings", json={"limits": LIMITS})
    assert (refused.status_code, refused.json()["detail"]["code"]) == (422, "over_ceiling")
    with pytest.raises(LucidError) as error, write_session() as session:
        budget.reserve(session, owner(), "ingest", "gemini", 5_000_001, confirmed_max=9_000_000)
    assert (error.value.status, error.value.code) == (402, "over_job_cap")


def test_your_wishes_reach_the_model_and_the_price(api, web, monkeypatch):
    from world import open_world

    monkeypatch.setenv("GEMINI_API_KEY", "g" * 20)
    from lucid_core import config

    config.get_settings.cache_clear()
    open_world(web)
    video = add_video()
    add_transcript(video)
    api.patch(
        "/api/settings",
        json={"prompts": {"summary": "Name each verse.", "insights": "", "comments": ""}},
    )
    api.patch(f"/api/videos/{video}/overrides", json={"focus": "Explain every Sanskrit term"})
    assert api.post(f"/api/videos/{video}/analyze", json={"kind": "summary"}).status_code == 200
    sent = [json.loads(r.content) for r in web.requests if b"native_language" in r.content]
    prompt = sent[0]["contents"][0]["parts"][-1]["text"]
    assert "For the summary: Name each verse." in prompt
    assert "For the insights: Explain every Sanskrit term" in prompt


def test_a_presets_model_and_source_are_used_unless_you_pick_one(api, web, monkeypatch):
    from world import YT_URL, open_world

    monkeypatch.setenv("GEMINI_API_KEY", "g" * 20)
    from lucid_core import config

    config.get_settings.cache_clear()
    open_world(web)
    api.post(
        "/api/presets", json={**PRESET, "handle": "@who", "model_id": "gemini:gemini-3.8-flash"}
    )
    web.on("GET", "https://www.youtube.com/oembed", {"title": "T", "author_name": "C",
           "author_url": "https://www.youtube.com/@Who"})  # fmt: skip
    from lucid_core import ytdlp

    monkeypatch.setattr(ytdlp, "metadata", lambda _url: {"duration": 60})

    def price(**more):
        reply = api.post("/api/videos/estimate", json={"url": YT_URL, **more})
        return reply.json()["micro_usd"]

    by_preset = price()
    assert by_preset == price(engine="captions", model_id="gemini:gemini-3.8-flash")
    assert by_preset != price(engine="gemini") and by_preset != price(
        model_id="gemini:gemini-3.5-flash-lite"
    )
    api.post("/api/videos/ingest", json={"url": YT_URL})
    with read_session() as session:
        assert session.query(Video).one().channel_handle == "@Who"

    # Saved before its handle was known: reading it again finds the handle, and so the preset.
    with write_session() as session:
        video = session.query(Video).one()
        video.channel_handle, video_id = "", video.id
        session.query(Job).delete()
    again = api.post(f"/api/videos/{video_id}/transcribe", json={"engine": "auto"})
    assert again.status_code == 202
    with read_session() as session:
        assert session.query(Job).one().params["model_id"] == "gemini:gemini-3.8-flash"


def test_modules_are_remembered(api):
    assert api.get("/api/settings").json()["modules"] == {}
    assert api.patch("/api/settings", json={"modules": {"car": False}}).json()["modules"] == {
        "car": False
    }
    assert api.patch("/api/settings", json={"modules": {"nope": False}}).status_code == 422


def test_a_preset_keeps_only_what_was_chosen_so_your_defaults_still_apply(api):
    api.patch("/api/settings", json={"pacing": pacing(1.1)})
    sent = {"handle": "@vedantany", "pacing": {"speech_speed": 1.6, "chapter_end_sec": 5}}
    made = api.post("/api/presets", json=sent).json()
    assert made["name"] == "@vedantany"
    video = add_video(channel_handle="@vedantany")
    paced = lambda: api.get(f"/api/videos/{video}").json()["effective_pacing"]  # noqa: E731
    assert (paced()["speech_speed"], paced()["pause_threshold_sec"]) == (1.6, 0.4)
    assert paced()["chapter_end_sec"] is None
    api.patch("/api/settings", json={"pacing": {**pacing(1.1), "pause_threshold_sec": 0.5}})
    assert (paced()["speech_speed"], paced()["pause_threshold_sec"]) == (1.6, 0.5)
    listed = api.get("/api/presets").json()[0]
    # What the page reads back can be sent again without choosing anything more.
    api.patch(f"/api/presets/{made['id']}", json={k: v for k, v in listed.items() if k != "id"})
    assert paced()["pause_threshold_sec"] == 0.5
