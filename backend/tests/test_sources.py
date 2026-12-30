import json

import pytest
from hypothesis import given
from hypothesis import strategies as st

from lucid_core.captions import paragraphs, parse_json3, parse_webvtt
from lucid_core.errors import LucidError
from lucid_core.urls import parse_source_url

YT = "https://www.youtube.com/watch?v=R3No-fFeiKs"


@pytest.mark.parametrize(
    "url",
    [
        YT,
        "  youtube.com/watch?v=R3No-fFeiKs&t=90s&list=PL123 ",
        "https://youtu.be/R3No-fFeiKs?si=abc",
        "https://m.youtube.com/shorts/R3No-fFeiKs",
        "https://www.youtube.com/live/R3No-fFeiKs?feature=share",
        "https://www.youtube-nocookie.com/embed/R3No-fFeiKs",
    ],
)
def test_youtube_forms_become_one_canonical_url(url):
    ref = parse_source_url(url)
    assert (ref.platform, ref.source_id, ref.url) == ("youtube", "R3No-fFeiKs", YT)


@pytest.mark.parametrize(
    "url",
    [
        "https://x.com/GoogleDeepMind/status/2136144985380864079?s=20",
        "https://twitter.com/GoogleDeepMind/status/2136144985380864079/video/1",
        "mobile.twitter.com/GoogleDeepMind/status/2136144985380864079",
    ],
)
def test_x_forms_become_one_canonical_url(url):
    ref = parse_source_url(url)
    assert (ref.platform, ref.source_id) == ("x", "2136144985380864079")
    assert ref.url == "https://x.com/GoogleDeepMind/status/2136144985380864079"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "hello world",
        "https://vimeo.com/123",
        "https://www.youtube.com/@SomeChannel",
        "https://www.youtube.com/watch?v=short",
        "https://www.youtube.com/playlist?list=PL123",
        "https://x.com/GoogleDeepMind",
        "https://youtube.com.evil.test/watch?v=R3No-fFeiKs",
        "file:///etc/passwd",
        "https://x.com/a/status/1\n--exec",
        "http://[bad",
    ],
)
def test_other_urls_are_refused(url):
    with pytest.raises(LucidError) as error:
        parse_source_url(url)
    assert error.value.code == "unsupported_url"


def test_json3_keeps_word_offsets_and_skips_layout_events():
    words, timed = parse_json3(
        json.dumps(
            {
                "events": [
                    {"tStartMs": 0, "dDurationMs": 5000, "id": 1},
                    {
                        "tStartMs": 1000,
                        "dDurationMs": 3000,
                        "segs": [{"utf8": "Hello"}, {"utf8": " big world", "tOffsetMs": 500}],
                    },
                    {"tStartMs": 1500, "dDurationMs": 10, "aAppend": 1, "segs": [{"utf8": "\n"}]},
                    {"tStartMs": 5000, "dDurationMs": 1000, "segs": [{"utf8": "it&#39;s"}]},
                ]
            }
        )
    )
    assert timed
    assert [w["text"] for w in words] == ["Hello", "big", "world", "it's"]
    assert [w["start"] for w in words] == [1.0, 1.5, 1.5, 5.0]
    assert words[0]["end"] == 1.5 and words[2]["end"] == 4.0


def test_webvtt_reads_hours_and_strips_tags():
    vtt = "WEBVTT\n\n1\n01:02:03.500 --> 01:02:05.000 align:start\n<v Ann>One &amp; <i>two</i>\n\n00:05.000 --> 00:06.000\nthree\n"
    assert parse_webvtt(vtt) == [
        {"text": "One & two", "start": 3723.5, "end": 3725.0},
        {"text": "three", "start": 5.0, "end": 6.0},
    ]


def word(text, start, length=0.3):
    return {"text": text, "start": start, "end": start + length}


def test_paragraphs_break_on_a_long_pause():
    result = paragraphs([word("one", 0), word("two", 0.4), word("three", 9)])
    assert [p["text"] for p in result] == ["one two", "three"]
    assert (result[0]["start"], result[0]["end"], result[1]["start"]) == (0, 0.7, 9)


def test_paragraphs_prefer_a_sentence_end_once_long_enough():
    spoken = [word(f"w{i}" + ("." if i % 10 == 9 else ""), i * 0.5) for i in range(200)]
    result = paragraphs(spoken)
    assert len(result) > 2
    assert all(p["text"].endswith(".") for p in result)


@given(
    st.lists(
        st.tuples(st.text("ab.க", min_size=1, max_size=6), st.floats(0, 4), st.floats(0.01, 2)),
        max_size=80,
    )
)
def test_paragraphs_keep_every_word_in_order(items):
    clock, spoken = 0.0, []
    for text, gap, length in items:
        clock += gap
        spoken.append(word(text, clock, length))
        clock += length
    result = paragraphs(spoken)
    assert " ".join(p["text"] for p in result).split() == [w["text"] for w in spoken]
    starts = [p["start"] for p in result]
    assert starts == sorted(starts)
    assert all(p["end"] >= p["start"] for p in result)


def test_captions_drop_speaker_change_marks():
    vtt = "WEBVTT\n\n00:01.000 --> 00:02.000\n&gt;&gt; Hello there. >> Yes, 5 > 3\n"
    assert parse_webvtt(vtt)[0]["text"] == "Hello there. Yes, 5 > 3"
    marked = json.dumps(
        {"events": [{"tStartMs": 0, "dDurationMs": 900, "segs": [{"utf8": ">> So"}]}]}
    )
    assert [w["text"] for w in parse_json3(marked)[0]] == ["So"]
