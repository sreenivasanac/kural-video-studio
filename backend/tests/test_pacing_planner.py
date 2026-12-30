"""What is cut, what is kept at its own speed, and where each moment lands."""

import json

import pytest
from hypothesis import given
from hypothesis import strategies as st

from lucid_core.captions import parse_json3
from lucid_pacing import vad
from lucid_pacing.config import PacingConfig
from lucid_pacing.planner import covers, cuts, map_chapters, plan, time_map, to_output, to_source


def silence(pauses, protected=()):
    return {"pauses": list(pauses), "protected": list(protected)}


def test_half_a_breath_is_kept_on_each_side_of_a_long_enough_pause():
    config = PacingConfig(pause_threshold_sec=0.4, kept_breath_sec=0.2)
    found = cuts(silence([[1000, 2000], [5000, 5390], [7000, 7400]]), config)
    assert found == [pytest.approx((1.1, 1.9)), pytest.approx((7.1, 7.3))]


def test_a_paced_talk_adds_up_by_hand():
    # 10 s with one 1 s pause at 4 s: 4.075 s + 5.075 s kept, both at 1.25x = 7.32 s.
    segments = plan(10, silence([[4000, 5000]]), PacingConfig())
    mapping = time_map(10, segments)
    assert mapping["output_duration_ms"] == pytest.approx(7320, abs=17)
    # Six seconds in is 0.925 s past the cut's end at 4.925 s... 1.075 s of speech later.
    assert to_output(mapping, 6000) == pytest.approx(4075 / 1.25 + 1075 / 1.25, abs=17)
    # Anything inside the cut lands where the cut is.
    assert to_output(mapping, 4500) == pytest.approx(4075 / 1.25, abs=17)


def test_music_keeps_its_speed_and_its_pauses_unless_switched_off():
    heard = silence([[2000, 3000], [12000, 13000]], [[10000, 20000]])
    kept = time_map(30, plan(30, heard, PacingConfig()))
    inside = [
        s for s in kept["segments"] if s["src_start_ms"] >= 10000 and s["src_end_ms"] <= 20000
    ]
    assert [round(s["rate"], 2) for s in inside] == [1.0]
    assert inside[0]["src_start_ms"] == 10000 and inside[0]["src_end_ms"] == 20000
    hurried = time_map(30, plan(30, heard, PacingConfig(keep_music=False)))
    assert hurried["output_duration_ms"] < kept["output_duration_ms"] - 2000
    assert all(s["rate"] > 1.2 for s in hurried["segments"])


def test_a_chapter_range_limits_the_plan():
    config = PacingConfig(speech_speed=1, chapter_start_sec=60, chapter_end_sec=90)
    mapping = time_map(600, plan(600, silence([[70000, 71000]]), config))
    assert mapping["segments"][0]["src_start_ms"] == 60000
    assert mapping["segments"][-1]["src_end_ms"] == 90000
    assert covers(mapping, 70500) and not covers(mapping, 59000) and not covers(mapping, 91000)


def test_without_a_silence_map_only_the_speed_changes():
    mapping = time_map(100, plan(100, None, PacingConfig(speech_speed=2)))
    assert len(mapping["segments"]) == 1 and mapping["output_duration_ms"] == 50_000


pauses = st.lists(st.tuples(st.integers(0, 3_600_000), st.integers(150, 9000)), max_size=60)


@st.composite
def talks(draw):
    spans, at = [], 0
    for gap, length in draw(
        st.lists(st.tuples(st.integers(40, 20_000), st.integers(150, 9000)), max_size=80)
    ):
        spans.append([at + gap, at + gap + length])
        at += gap + length
    music = [[s[1] + 1, s[1] + 5000] for s in spans[:: draw(st.integers(5, 30))]]
    config = PacingConfig(
        pause_threshold_sec=draw(st.floats(0.15, 0.5)),
        kept_breath_sec=draw(st.floats(0.08, 0.3)),
        speech_speed=draw(st.floats(1, 2)),
        keep_music=draw(st.booleans()),
    )
    return at / 1000 + draw(st.floats(1, 60)), silence(spans, music), config


@given(talks())
def test_no_plan_ever_drifts_or_loses_order(talk):
    duration, heard, config = talk
    segments = plan(duration, heard, config)
    assert segments[0].first_frame == 0
    for a, b in zip(segments, segments[1:], strict=False):
        assert a.last_frame == b.first_frame  # nothing missing or doubled in the output
        assert b.src_start >= a.src_end - 1e-9


@given(talks())
def test_rounding_to_frames_never_adds_up(talk):
    duration, heard, config = talk
    segments = plan(duration, silence(heard["pauses"]), config)
    spoken = 0.0  # added up without rounding, the way a listener's clock would
    for s in segments:
        assert abs(s.out_start - spoken) <= 1 / 60 + 1e-6
        spoken += (s.src_end - s.src_start) / config.speech_speed
    assert abs(segments[-1].out_end - spoken) <= 1 / 60 + 1e-6


@given(talks(), st.floats(0, 1))
def test_a_moment_goes_there_and_back(talk, share):
    mapping = time_map(talk[0], plan(*talk))
    out = share * mapping["output_duration_ms"]
    assert to_output(mapping, to_source(mapping, out)) == pytest.approx(out, abs=1)


def words(*times):
    return [{"start": a, "end": b, "text": "x"} for a, b in times]


def test_word_times_only_count_when_they_are_exact():
    spoken = words((0, 1), (1.2, 2), (4, 5))
    assert vad.from_words(spoken, approximate=False)["pauses"] == [[2000, 4000]]
    assert vad.from_words(spoken, approximate=False)["music_analyzed"] is False
    # Gemini's segments run into each other and carry no words: nothing may be promised.
    assert vad.from_words(None, approximate=True) is None
    assert vad.from_words(spoken, approximate=True) is None
    assert vad.from_words(words((0, 1), (1.4, 2)), approximate=False) is None


def heard(*parts):
    """(kind, seconds) parts as detector slices of 32 ms."""
    slices = []
    for kind, seconds in parts:
        for i in range(round(seconds / 0.032)):
            slices.append(
                {
                    "talk": vad.Slice(True, 300 if i % 4 == 0 else 3000, 150 if i % 6 == 0 else 40),
                    "drone": vad.Slice(False, 2000, 45),
                    # Group chanting over a tanpura hisses now and then but never dips.
                    "chant": vad.Slice(i % 2 == 0, 5000, 90 if i % 8 == 0 else 45),
                    "quiet": vad.Slice(False, 5, 30),
                }[kind]
            )
    return vad.map_slices(slices, 0.032)


def test_a_quiet_gap_is_a_pause_and_a_drone_is_music():
    found = heard(("talk", 10), ("quiet", 2), ("talk", 10), ("drone", 8), ("talk", 10))
    assert found["pauses"] == [[pytest.approx(10000, abs=70), pytest.approx(12000, abs=70)]]
    assert len(found["protected"]) == 1
    start, end = found["protected"][0]
    assert start == pytest.approx(22000, abs=1100) and end == pytest.approx(30000, abs=1100)


def test_chanting_is_protected_and_a_talk_is_not():
    assert heard(("chant", 20))["protected"] == [[0, pytest.approx(20000, abs=70)]]
    assert heard(("talk", 60))["protected"] == []


def test_a_part_outside_the_talk_is_an_error_and_not_the_whole_talk():
    with pytest.raises(ValueError, match="Nothing from 90"):
        plan(40, None, PacingConfig(chapter_start_sec=90, chapter_end_sec=95))


def test_chapters_of_nothing_are_nothing():
    assert map_chapters({"segments": []}, [("Opening", 0)]) == []


def test_caption_lines_say_nothing_about_pauses():
    """A line goes away while the person talks on, however few words it has."""
    line = lambda at, *segs: {"tStartMs": at, "dDurationMs": 1000, "segs": list(segs)}  # noqa: E731
    lines = [line(0, {"utf8": "Hello"}), line(4000, {"utf8": "World"})]
    assert parse_json3(json.dumps({"events": lines}))[1] is False
    spoken = [line(0, {"utf8": "Hello"}, {"utf8": " big", "tOffsetMs": 300}), lines[1]]
    assert parse_json3(json.dumps({"events": spoken}))[1] is True
    # Nor do lines saved before Lucid kept them apart, when their words start together.
    assert vad.from_words(words((0, 2), (0, 2), (9, 11)), False) is None
