"""Tests for canonical YouTube & X URL parsing, json3/WebVTT parsers, and Supadata fallback."""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from kural_core.ingestion import (
    SupadataClient,
    parse_source_url,
    parse_webvtt,
    parse_youtube_json3,
)


@pytest.mark.parametrize(
    ("raw_url", "platform", "source_id", "kind"),
    [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s", "youtube", "dQw4w9WgXcQ", "watch"),
        ("https://m.youtube.com/watch?v=AbCdEf12345", "youtube", "AbCdEf12345", "watch"),
        ("https://www.youtube.com/shorts/XyZ_9876-54", "youtube", "XyZ_9876-54", "shorts"),
        ("https://youtu.be/dQw4w9WgXcQ?si=abc", "youtube", "dQw4w9WgXcQ", "shortlink"),
        ("https://www.youtube.com/live/LiveId12345?feature=share", "youtube", "LiveId12345", "live"),
        ("https://x.com/dushyanth/status/1899999999999999999", "x", "1899999999999999999", "status"),
        ("https://twitter.com/vedantany/status/1234567890123456789", "x", "1234567890123456789", "status"),
        ("https://mobile.twitter.com/i/web/status/9876543210987654321", "x", "9876543210987654321", "status"),
    ],
)
def test_parse_source_url_supported_variants(
    raw_url: str, platform: str, source_id: str, kind: str
) -> None:
    parsed = parse_source_url(raw_url)
    assert parsed.platform == platform
    assert parsed.source_id == source_id
    assert parsed.kind == kind
    if platform == "youtube":
        assert parsed.canonical_url == f"https://www.youtube.com/watch?v={source_id}"
    else:
        assert source_id in parsed.canonical_url


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "https://vimeo.com/123456",
        "https://youtube.com/watch?v=short",
        "https://x.com/dushyanth/likes",
    ],
)
def test_parse_source_url_rejects_invalid(bad_url: str) -> None:
    with pytest.raises(ValueError):
        parse_source_url(bad_url)


def test_parse_youtube_json3_preserves_word_offsets() -> None:
    payload = {
        "events": [
            {
                "tStartMs": 1000,
                "dDurationMs": 2500,
                "segs": [
                    {"utf8": "Advaita", "tOffsetMs": 0},
                    {"utf8": " Vedanta", "tOffsetMs": 600},
                    {"utf8": " teaches", "tOffsetMs": 1300},
                    {"utf8": " Atman", "tOffsetMs": 1900},
                ],
            },
            {
                "tStartMs": 4200,
                "dDurationMs": 1800,
                "segs": [{"utf8": "Tat Tvam Asi.", "tOffsetMs": 0}],
            },
        ]
    }
    segments, granularity = parse_youtube_json3(json.dumps(payload))
    assert granularity == "word"
    assert len(segments) == 2
    assert segments[0].text_codemix == "Advaita Vedanta teaches Atman"
    assert segments[0].words is not None
    assert [w.w for w in segments[0].words] == ["Advaita", "Vedanta", "teaches", "Atman"]
    assert segments[0].words[0].s == 1000
    assert segments[0].words[1].s == 1600
    assert segments[0].words[2].s == 2300
    assert segments[0].words[3].s == 2900
    assert segments[0].words[3].e == 3500


def test_parse_webvtt_cues_and_inline_words() -> None:
    vtt = """WEBVTT

00:00:01.000 --> 00:00:04.500
Margazhi<00:00:01.800><c> thingal</c><00:00:02.600><c> Thiruppavai</c>

00:05.000 --> 00:08.250
Andal sings in Srivilliputhur.
"""
    segments, granularity = parse_webvtt(vtt)
    assert granularity == "word"
    assert len(segments) == 2
    assert segments[0].start_ms == 1000
    assert segments[0].end_ms == 4500
    assert segments[0].text_codemix == "Margazhi thingal Thiruppavai"
    assert segments[0].words is not None
    assert segments[0].words[1].w == "thingal"
    assert segments[0].words[1].s == 1800
    assert segments[1].start_ms == 5000
    assert segments[1].end_ms == 8250
    assert segments[1].text_codemix == "Andal sings in Srivilliputhur."


@pytest.mark.asyncio
async def test_supadata_client_mocked() -> None:
    with respx.mock(assert_all_called=True) as mock:
        route = mock.get("https://api.supadata.ai/v1/transcript").mock(
            return_value=httpx.Response(
                200,
                json={
                    "lang": "ta",
                    "creditsUsed": 2,
                    "content": [
                        {"text": "Thiruppavai Pasuram 1", "offset": 0, "duration": 3200},
                        {"text": "Andal invokes Narayana", "offset": 3500, "duration": 2900},
                    ],
                },
            )
        )
        client = SupadataClient(api_key="test-supadata-key")
        transcript, credits = await client.fetch_transcript(
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ", video_id="vid_1"
        )
        assert route.called
        assert route.calls[0].request.headers["x-api-key"] == "test-supadata-key"
        assert credits == 2
        assert transcript.provider == "supadata"
        assert transcript.timestamp_granularity == "chunk"
        assert len(transcript.segments) == 2
        assert segments_text(transcript) == ["Thiruppavai Pasuram 1", "Andal invokes Narayana"]


def segments_text(transcript) -> list[str]:
    return [s.text_codemix for s in transcript.segments]
