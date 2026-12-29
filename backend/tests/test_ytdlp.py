import subprocess

import pytest

from lucid_core import ytdlp
from lucid_core.errors import LucidError

URL = "https://www.youtube.com/watch?v=R3No-fFeiKs"


@pytest.fixture
def ran(monkeypatch):
    """Capture commands; `answers` are (exit code, stderr) in order."""
    calls, answers = [], []

    def fake(command, **options):
        calls.append((command, options))
        exit_code, stderr = answers.pop(0) if answers else (0, "")
        return subprocess.CompletedProcess(command, exit_code, "{}", stderr)

    monkeypatch.setattr(ytdlp.subprocess, "run", fake)
    fake.calls, fake.answers = calls, answers
    return fake


def test_every_command_is_cookie_free_and_keeps_the_url_out_of_the_options():
    command = ytdlp.build_command(["--skip-download"], URL)
    assert command[1:4] == ["--ignore-config", "--no-cookies", "--no-cookies-from-browser"]
    assert "--cookies-from-browser" not in command
    assert command[-2:] == ["--", URL]


@pytest.mark.parametrize("case", ["unset", "exists", "missing"])
def test_plugin_folder_is_passed_only_when_it_exists(settings, tmp_path, case):
    settings.ytdlp_plugin_dir = {"unset": "", "exists": str(tmp_path), "missing": "/no/such"}[case]
    command = ytdlp.build_command([], URL)
    if case == "exists":
        assert command[command.index("--plugin-dirs") + 1] == str(tmp_path)
    else:
        assert "--plugin-dirs" not in command
    assert (
        ytdlp.plugin_status() == {"unset": "not set", "exists": "ready", "missing": "missing"}[case]
    )


def test_our_keys_are_not_passed_to_yt_dlp(ran, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    ytdlp.run([], URL)
    assert "secret" not in str(ran.calls[0][1]["env"])
    assert set(ran.calls[0][1]["env"]) <= {"PATH", "HOME", "LANG", "TMPDIR"}


def test_proxy_is_tried_first_then_the_direct_route(ran, settings, caplog):
    settings.ytdlp_proxy_url = "http://user:hunter2@proxy.test:1"
    ran.answers += [
        (1, "ERROR: via http://user:hunter2@proxy.test:1 Sign in to confirm you’re not a bot")
    ]
    ytdlp.run([], URL)
    assert ["--proxy" in command for command, _ in ran.calls] == [True, False]
    assert "hunter2" not in caplog.text


@pytest.mark.parametrize(
    ("stderr", "code"),
    [
        ("ERROR: [youtube] x: Sign in to confirm you’re not a bot. Use --cookies", "blocked"),
        ("ERROR: [youtube] x: Sign in to confirm your age.", "age_restricted"),
        ("ERROR: [youtube] x: Private video. Sign in if you've been granted access", "private"),
        ("ERROR: [youtube] x: Video unavailable. This video has been removed", "deleted"),
        ("ERROR: [twitter] 1: No video could be found in this tweet", "not_a_video"),
        ("ERROR: something new", "fetch_failed"),
    ],
)
def test_errors_are_named_and_raw_output_is_not_shown(ran, stderr, code):
    ran.answers += [(1, stderr)]
    with pytest.raises(LucidError) as error:
        ytdlp.run([], URL)
    assert error.value.code == code
    assert "ERROR" not in error.value.message


def test_download_video_rejects_audio_only_leftover(monkeypatch, tmp_path):
    audio_file = tmp_path / "source.mp4"
    audio_file.write_bytes(b"fake")
    monkeypatch.setattr(ytdlp, "_download", lambda *_: audio_file)
    monkeypatch.setattr(ytdlp.media, "probe", lambda *_: {"kind": "audio"})
    with pytest.raises(LucidError) as error:
        ytdlp.download_video(URL, tmp_path)
    assert error.value.code == "too_large"
    assert not audio_file.exists()
