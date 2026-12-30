"""Real renders, decoded and measured."""

import json
import subprocess
from itertools import pairwise
from pathlib import Path

import pytest
from clips import ffmpeg, heard_at, make_talk, seen_at

from lucid_pacing import ffmpeg as tools
from lucid_pacing import render_mp4 as mp4
from lucid_pacing import vad
from lucid_pacing.config import PacingConfig
from lucid_pacing.planner import plan, time_map, to_output
from lucid_pacing.render_m4a import measure, render_m4a

SPEECH = Path(__file__).parents[2] / "apps/web/public/samples/original.mp3"
STILL = lambda _: None  # noqa: E731


def pauses_every(seconds, step=2.0, length=0.8):
    count = int(seconds / step)
    return {
        "pauses": [[round((i * step + 1) * 1000), round((i * step + 1 + length) * 1000)]
                   for i in range(count)],
        "protected": [],
    }  # fmt: skip


@pytest.fixture(scope="module")
def talk(tmp_path_factory):
    return make_talk(tmp_path_factory.mktemp("clips") / "talk.mp4", 64, MARKS)


# 0.3 s or more into a two-second beat whose pauses run from 1.0 to 1.8, so never inside a cut. Each
# is on another frame of the second and just before it, so the flash is sure to begin on that frame.
MARKS = [(4 * k + 9 / 30 + k % 12 / 30) - 0.0005 for k in range(1, 16)]


@pytest.mark.parametrize("speed", [1.2, 1.25, 1.5, 2])
def test_sound_and_picture_stay_within_20_ms_across_many_pieces(talk, tmp_path, monkeypatch, speed):
    # 211 frames is no whole number of AAC frames, so padding at a join would show up as drift.
    monkeypatch.setattr(mp4, "CHUNK_FRAMES", 211)
    segments = plan(64, pauses_every(64), PacingConfig(speech_speed=speed))
    out = tmp_path / "out.mp4"
    seen: list[float] = []
    mp4.render_mp4(talk, segments, tmp_path, out, seen.append)

    mapping = time_map(64, segments)
    assert segments[-1].last_frame > 211 * 3
    for mark in MARKS:
        expected = to_output(mapping, mark * 1000) / 1000
        heard, seen_flash = heard_at(out, expected, 0.4), seen_at(out, expected, 0.4)
        assert abs(heard - expected) <= 0.020
        assert abs(seen_flash - expected) <= 0.020
        assert abs(heard - seen_flash) <= 0.020

    streams = {s["codec_type"]: s for s in tools.probe(out)["streams"]}
    video, audio = streams["video"], streams["audio"]
    assert (video["codec_name"], video["pix_fmt"]) == ("h264", "yuv420p")
    assert (audio["codec_name"], audio["profile"], audio["sample_rate"]) == ("aac", "LC", "48000")
    assert out.read_bytes().index(b"moov") < out.read_bytes().index(b"mdat")
    assert seen == sorted(seen) and seen[-1] == pytest.approx(1)


def test_pictures_run_on_across_cuts_and_pieces(talk, tmp_path, monkeypatch):
    monkeypatch.setattr(mp4, "CHUNK_FRAMES", 100)
    segments = plan(20, pauses_every(20), PacingConfig())
    out = tmp_path / "out.mp4"
    mp4.render_mp4(talk, segments, tmp_path, out, STILL)
    listed = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "frame=pts_time",
         "-of", "csv=p=0", str(out)],
        capture_output=True, text=True,
    ).stdout.split()  # fmt: skip
    times = [float(line.strip(",")) for line in listed]
    gaps = [b - a for a, b in pairwise(times)]
    # 30 pictures a second at 1.25x are 27 ms apart. One may be dropped at a cut, or fall beside it.
    assert min(gaps) > 0 and max(gaps) < 0.061
    assert times[0] < 0.03 and times[-1] == pytest.approx(segments[-1].out_end, abs=0.06)


@pytest.mark.parametrize("speed", [1, 1.25, 1.5])
def test_a_flash_exactly_where_two_pieces_meet_is_on_time(tmp_path, monkeypatch, speed):
    """Reading starts a little before a piece does, and none of that may be shown in it."""
    monkeypatch.setattr(mp4, "CHUNK_FRAMES", 300)
    source = make_talk(tmp_path / "talk.mp4", 24, [10 * speed])
    out = tmp_path / "out.mp4"
    mp4.render_mp4(source, plan(24, None, PacingConfig(speech_speed=speed)), tmp_path, out, STILL)
    heard, seen_flash = heard_at(out, 10, 0.4), seen_at(out, 10, 0.4)
    assert abs(heard - 10) <= 0.020
    assert abs(seen_flash - 10) <= 0.020
    assert abs(heard - seen_flash) <= 0.020


def test_a_big_picture_comes_out_at_720p(tmp_path):
    source = make_talk(tmp_path / "big.mp4", 3, [1], size="1920x1080")
    mp4.render_mp4(source, plan(3, None, PacingConfig()), tmp_path, tmp_path / "o.mp4", STILL)
    video = next(s for s in tools.probe(tmp_path / "o.mp4")["streams"] if s["height"])
    assert (video["width"], video["height"]) == (1280, 720)


def test_stopping_a_render_stops_ffmpeg(talk, tmp_path):
    class Stopped(Exception):
        pass

    def stop(_):
        raise Stopped

    with pytest.raises(Stopped):
        mp4.render_mp4(talk, plan(64, None, PacingConfig()), tmp_path, tmp_path / "o.mp4", stop)
    assert subprocess.run(["pgrep", "-f", str(tmp_path)], capture_output=True).stdout == b""


def test_car_audio_of_a_normal_talk(tmp_path):
    duration = float(tools.probe(SPEECH)["format"]["duration"])
    segments = plan(duration, vad.listen(SPEECH, duration, STILL), PacingConfig())
    out = tmp_path / "car.m4a"
    chapters = [("Start = here; #1", 0.0), ("Second", duration * 1000 / 2)]
    made = render_m4a(SPEECH, segments, tmp_path, out, STILL, "பேச்சு", chapters)
    check_car_audio(out, segments, made)

    info = tools.probe(out)
    assert info["format"]["tags"]["title"] == "பேச்சு"
    assert [c["tags"]["title"] for c in info["chapters"]] == ["Start = here; #1", "Second"]
    expected = to_output(time_map(duration, segments), duration * 1000 / 2) / 1000
    assert float(info["chapters"][1]["start_time"]) == pytest.approx(expected, abs=0.02)
    assert float(info["chapters"][1]["end_time"]) == pytest.approx(segments[-1].out_end, abs=0.02)


def test_car_audio_of_a_quiet_talk_with_loud_peaks(tmp_path):
    """The case where ffmpeg's own second pass gives up on a steady gain and misses by 5 dB."""
    source = tmp_path / "peaky.wav"
    ffmpeg("-i", str(SPEECH), "-af",
           "volume=-12dB,aeval='val(0)+0.65*sin(2*PI*900*t)*lt(mod(t,3),0.004)':c=same",
           "-ac", "1", "-ar", "48000", str(source))  # fmt: skip
    duration = float(tools.probe(source)["format"]["duration"])
    segments = plan(duration, None, PacingConfig(speech_speed=1))
    made = render_m4a(source, segments, tmp_path, tmp_path / "car.m4a", STILL)
    assert float(made.report["pass_1"]["input_i"]) < -26
    assert float(made.report["pass_1"]["input_tp"]) > -8
    assert made.report["method"] == "gain_and_limiter"
    check_car_audio(tmp_path / "car.m4a", segments, made)


def test_loudnorm_giving_up_on_a_steady_gain_is_noticed(tmp_path):
    """It also does so for a short steady sound, with all the room above the peaks it needs."""
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=300:duration=12:sample_rate=48000",
           str(tmp_path / "tone.wav"))  # fmt: skip
    segments = plan(12, None, PacingConfig(speech_speed=1))
    made = render_m4a(tmp_path / "tone.wav", segments, tmp_path, tmp_path / "car.m4a", STILL)
    check_car_audio(tmp_path / "car.m4a", segments, made)


def check_car_audio(path, segments, made):
    found = measure(path, 1, STILL)
    assert found == made.loudness
    assert -17 <= found.lufs <= -15 and found.true_peak <= -1
    if made.report["method"] == "loudnorm":
        assert made.report["pass_2"]["normalization_type"] == "linear"
    else:
        assert made.report["method"] == "gain_and_limiter"
    audio = tools.probe(path)["streams"][0]
    assert (audio["codec_name"], audio["profile"]) == ("aac", "LC")
    assert (audio["sample_rate"], audio["channels"]) == ("48000", 1)
    assert 50_000 < int(audio["bit_rate"]) < 78_000
    assert float(audio["duration"]) == pytest.approx(segments[-1].out_end, abs=0.05)


def test_silence_is_refused(tmp_path):
    ffmpeg("-f", "lavfi", "-i", "anullsrc=d=4", str(tmp_path / "s.wav"))
    with pytest.raises(tools.RenderError, match="no sound"):
        render_m4a(
            tmp_path / "s.wav", plan(4, None, PacingConfig()), tmp_path, tmp_path / "o.m4a", STILL
        )


@pytest.mark.parametrize("flag", ["-/filter_complex", "-filter_complex_script"])
def test_the_filter_option_comes_from_asking_ffmpeg(monkeypatch, flag):
    """ffmpeg 6.1 knows only the old name and ffmpeg 9 only the new one."""
    asked = []

    def answer(command, **_):
        asked.append(command)
        return subprocess.CompletedProcess(command, 0 if flag in command else 8)

    tools.filter_flag.cache_clear()
    monkeypatch.setattr(tools.subprocess, "run", answer)
    try:
        assert tools.filter_flag() == flag
        assert tools.filter_flag() == flag and len(asked) <= 2  # asked once per process
    finally:
        tools.filter_flag.cache_clear()


def test_this_ffmpeg_takes_one_of_them():
    assert tools.filter_flag() in ("-/filter_complex", "-filter_complex_script")


def test_a_real_talk_has_pauses_and_no_music():
    duration = float(tools.probe(SPEECH)["format"]["duration"])
    found = vad.listen(SPEECH, duration, STILL)
    assert found["source"] == "vad" and found["protected"] == []
    assert len(found["pauses"]) >= 3
    json.dumps(found)
