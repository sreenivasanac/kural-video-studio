"""Classifier cases. The three talks and Sarvam's en-IN answer for the first two were measured in
docs/research/sarvam-spike-results.md."""

import pytest

from lucid_core.indic import classify, classify_transcript

TANGLISH = (
    "katru karavai kanangal pala. Asangheya kalyana guna ganaam tells Bhagavat Ramanuja. "
    "Andal Thiruppavai pasuram"
)


@pytest.mark.parametrize(
    ("title", "channel", "expected"),
    [
        ("Thiruppavai Upanyasam by Dushyanth Sridhar", "Desika Daya", "ta"),
        ("திருப்பாவை விளக்கம்", "", "ta"),
        ("Aparokshanubhuti | Swami Sarvapriyananda", "Vedanta Society of New York", "sa"),
        ("हिंदी में समझिए मशीन लर्निंग", "", "hi"),
        ("श्रीमद्भगवद्गीता संस्कृत श्लोक", "", "sa"),
        ("Deep Dive into LLMs like ChatGPT", "Andrej Karpathy", None),
        ("How to travel India on a budget", "Some Vlogger", None),
        ("", "", None),
    ],
)
def test_title_and_channel(title, channel, expected):
    assert classify(title=title, channel=channel) == expected


def test_channel_preset_wins_over_the_title():
    assert classify(title="Weekly talk", channel="My Guru", preset="ta") == "ta"


def test_sarvam_language_code_alone_is_not_trusted():
    assert classify_transcript("en-IN", TANGLISH, guess="ta") == "ta"
    assert classify_transcript("en-IN", "This is about machine learning and robots.", None) is None


@pytest.mark.parametrize(("code", "expected"), [("ta-IN", "ta"), ("hi-IN", "hi"), ("sa-IN", "sa")])
def test_a_definite_indic_code_is_used(code, expected):
    assert classify_transcript(code, "", guess=None) == expected


def test_indic_script_in_the_transcript_decides():
    assert classify_transcript("en-IN", "இது ஒரு நல்ல நாள் " * 5, guess=None) == "ta"
    assert classify_transcript("en-IN", "यह बहुत अच्छा है और हम सीखते हैं " * 5, guess=None) == "hi"


def test_a_few_quoted_verses_do_not_make_an_english_talk_hindi():
    talk = "The teacher quotes one verse and then explains it in English. " * 40 + "यह मेरा है"
    assert classify_transcript("en-IN", talk, guess=None) is None
