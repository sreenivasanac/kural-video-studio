"""One-time script to generate real, MIT-safe sample audio assets for Kural Video Studio.

Reads ``SARVAM_API_KEY`` and ``ELEVENLABS_API_KEY`` from ``.env`` without printing secret values.
Outputs to ``apps/web/public/samples/``:
  - dushyanth-04-orig.m4a
  - dushyanth-04-paced.m4a
  - dushyanth-04-voice-american.mp3
  - dushyanth-04-voice-british.mp3
  - sarvapriyananda-01-orig.m4a
  - sarvapriyananda-01-paced.m4a
  - sarvapriyananda-01-voice-american.mp3
  - sarvapriyananda-01-voice-british.mp3
"""

from __future__ import annotations

import asyncio
import io
import json
import re
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
OUT_DIR = REPO_ROOT / "apps" / "web" / "public" / "samples"
sys.path.insert(0, str(BACKEND_DIR))

from kural_core.config import AppSettings  # noqa: E402
from kural_core.contracts import PacingConfig  # noqa: E402
from kural_pacing import (  # noqa: E402
    build_edl_from_intervals,
    detect_speech_intervals,
    extract_pcm_wav_16k,
    render_car_m4a,
)
from kural_voice.providers import (  # noqa: E402
    ElevenLabsVoiceChangerClient,
    SarvamDubClient,
    extract_audio_slice,
)

PAUSE_MS = 1400

DISCOURSES = [
    {
        "slug": "dushyanth-04",
        "video_id": "vid_sample_dushyanth_04",
        "title": "Thiruppavai Pasuram 4: Aazhi Mazhai Kanna",
        "language_code": "ta-IN",
        "speaker": "aditya",
        "segments": [
            "Andal in Thiruppavai நாலாவது பாசுரத்தில் சொல்கிறாள் — ஆழி மழைக்கண்ணா ஒன்று நீ கை கரவேல். She addresses Parjanya Devata as an instrument of Narayana’s grace.",
            "Notice how அவள் சொல்ற image எவ்வளவு vivid-ஆ இருக்கு: ஆழியுள் புக்கு முகந்து கொடு ஆர்த்தேறி — dive deep into the ocean, draw the water up, and rise roaring like a monsoon cloud.",
            "ஊழி முதல்வன் உருவம் போல் மெய் கறுத்து — the cloud turns dark like the Primordial Lord, flashing like the Sudarshana Chakram in Padmanabha’s right hand.",
            "இங்கே ஒரு subtle-ஆன philosophical layer இருக்கு. சார்ங்கம் உதைத்த சரமழை போல் — just as arrows from the Sarnga bow never miss, an Acharya’s grace reaches every sincere seeker.",
            "கடைசி வரியில் Andal concludes: வாழ உலகினில் பெய்திடாய் — pour so the whole world may flourish, not just Ayarpadi. That universal outlook is the heartbeat of Divya Prabandham.",
        ],
    },
    {
        "slug": "sarvapriyananda-01",
        "video_id": "vid_sample_sarvapriyananda_01",
        "title": "Who Am I? — Drg-Drsya-Viveka & Advaita Vedanta",
        "language_code": "en-IN",
        "speaker": "anand",
        "segments": [
            "In the first verse of दृग्दृश्यविवेक (Drg-Drsya-Viveka), Advaita Vedanta draws its sharpest line: रूपं दृश्यं लोचनं दृक् — form is the seen, the eye is the seer.",
            "Then it goes deeper: तद्दृश्यं दृक्तु मानसम् — even the eyes are known by the mind, and every वृत्ति (vritti) is witnessed directly by साक्षी (Sakshi), pure awareness.",
            "Notice the consequence: whatever you can observe — anger, fatigue, even doubt about Brahman — is दृश्य (drsya), an object in awareness, never the subject you are.",
            "The Sakshi is never seen as an object. Just as light reveals every chair in this room without needing another lamp, Atman is स्वयंप्रकाश (self-luminous).",
            "Verify this right now in direct experience — अपरोक्षानुभूति (aparokshanubhuti). You do not manufacture awareness; you stop misidentifying with passing scenery.",
        ],
    },
]


def _wav_duration_ms(wav_bytes: bytes) -> int:
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        return int(round((w.getnframes() / float(w.getframerate())) * 1000.0))


def _stitch_with_pauses(parts: list[bytes], pause_ms: int) -> tuple[bytes, list[dict[str, int]]]:
    buf = io.BytesIO()
    timings: list[dict[str, int]] = []
    cursor_ms = 0
    params = None
    with wave.open(buf, "wb") as out_wav:
        for idx, raw in enumerate(parts):
            with wave.open(io.BytesIO(raw), "rb") as in_wav:
                cur_params = in_wav.getparams()
                if params is None:
                    params = cur_params
                    out_wav.setparams(params)
                frames = in_wav.readframes(in_wav.getnframes())
                seg_dur_ms = int(round((in_wav.getnframes() / float(in_wav.getframerate())) * 1000.0))
                timings.append({"seq": idx, "start_ms": cursor_ms, "end_ms": cursor_ms + seg_dur_ms})
                out_wav.writeframes(frames)
                cursor_ms += seg_dur_ms
                if idx + 1 < len(parts):
                    silence_frames = int(round((pause_ms / 1000.0) * params.framerate))
                    frame_bytes = silence_frames * params.nchannels * params.sampwidth
                    out_wav.writeframes(b"\x00" * frame_bytes)
                    cursor_ms += pause_ms
    return buf.getvalue(), timings


def _encode_m4a(wav_path: Path, m4a_path: Path, title: str) -> None:
    res = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-i",
            str(wav_path),
            "-metadata",
            f"title={title}",
            "-c:a",
            "aac",
            "-profile:a",
            "aac_low",
            "-b:a",
            "64k",
            "-ar",
            "44100",
            "-movflags",
            "+faststart",
            str(m4a_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    _ = res


def _verify_audio(path: Path) -> dict[str, object]:
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name:format=duration,size",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(probe.stdout)
    streams = info.get("streams") or []
    if not any(s.get("codec_type") == "audio" for s in streams):
        raise RuntimeError(f"{path.name}: missing audio stream")
    duration_sec = float((info.get("format") or {}).get("duration") or 0.0)
    if duration_sec <= 15.0:
        raise RuntimeError(f"{path.name}: duration {duration_sec:.2f}s <= 15s")
    vol = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True,
        text=True,
        check=True,
    )
    m = re.search(r"max_volume:\s*([-\d.]+)\s*dB", vol.stderr)
    max_db = float(m.group(1)) if m else -99.0
    if max_db <= -25.0:
        raise RuntimeError(f"{path.name}: too quiet (max_volume={max_db} dB)")
    return {
        "file": path.name,
        "duration_sec": round(duration_sec, 3),
        "bytes": path.stat().st_size,
        "max_volume_db": max_db,
    }


async def main() -> None:
    cfg = AppSettings()
    if not cfg.sarvam_api_key:
        raise RuntimeError("SARVAM_API_KEY is missing from .env")
    if not cfg.elevenlabs_api_key:
        raise RuntimeError("ELEVENLABS_API_KEY is missing from .env")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sarvam = SarvamDubClient(cfg.sarvam_api_key)
    eleven = ElevenLabsVoiceChangerClient(cfg.elevenlabs_api_key)
    pacing_cfg = PacingConfig(
        base_speed=1.20,
        pause_floor_ms=220,
        breath_pad_ms=80,
        silence_speed=2.6,
        vad_threshold=0.5,
        adaptive_curve_enabled=True,
        target_syllables_per_sec=5.2,
        stretch_engine="sonic",
    )

    summary: dict[str, object] = {"discourses": {}, "total_chars_sarvam": 0, "voice_clips_sec": 0}
    total_chars = 0
    total_voice_sec = 0.0

    for spec in DISCOURSES:
        slug = spec["slug"]
        orig_m4a = OUT_DIR / f"{slug}-orig.m4a"
        paced_m4a = OUT_DIR / f"{slug}-paced.m4a"
        seg_timings: list[dict[str, int]] = []

        with tempfile.TemporaryDirectory(prefix=f"kural_sample_{slug}_") as tmpdir:
            tmp = Path(tmpdir)
            if not orig_m4a.is_file():
                wav_parts: list[bytes] = []
                for idx, text in enumerate(spec["segments"]):
                    total_chars += len(text)
                    audio_bytes, _ext = await sarvam.synthesize(
                        text,
                        language_code=spec["language_code"],
                        params={"model": "bulbul:v3", "speaker": spec["speaker"], "pace": 1.0},
                    )
                    wav_parts.append(audio_bytes)
                    print(f"[sarvam] {slug} seg {idx}: {_wav_duration_ms(audio_bytes)}ms ({len(text)} chars)", file=sys.stderr)

                stitched_wav, seg_timings = _stitch_with_pauses(wav_parts, PAUSE_MS)
                orig_wav_path = tmp / f"{slug}-orig.wav"
                orig_wav_path.write_bytes(stitched_wav)
                _encode_m4a(orig_wav_path, orig_m4a, spec["title"])
            else:
                print(f"[reuse] {orig_m4a.name}", file=sys.stderr)

            pcm_wav = await extract_pcm_wav_16k(orig_m4a, tmp / "pcm16.wav")
            intervals, total_ms, vad_engine = await asyncio.to_thread(
                detect_speech_intervals, pcm_wav, threshold=pacing_cfg.vad_threshold
            )
            edl = build_edl_from_intervals(intervals, total_ms, pacing_cfg)
            paced_res = await render_car_m4a(
                orig_m4a,
                paced_m4a,
                edl,
                title=f"{spec['title']} (Smart Paced)",
                target_lufs=-16.0,
                bitrate="64k",
            )
            if not seg_timings:
                # Group speech intervals split by >= 800ms lecture pauses back into segment boundaries
                groups: list[list[tuple[int, int]]] = []
                for iv in intervals:
                    s_ms, e_ms = int(iv.start_ms), int(iv.end_ms)
                    if not groups or s_ms - groups[-1][-1][1] >= 800:
                        groups.append([(s_ms, e_ms)])
                    else:
                        groups[-1].append((s_ms, e_ms))
                seg_timings = [
                    {"seq": idx, "start_ms": g[0][0], "end_ms": g[-1][1]}
                    for idx, g in enumerate(groups)
                ]

            slice_mp3 = tmp / f"{slug}-slice-25s.mp3"
            await extract_audio_slice(orig_m4a, slice_mp3, start_ms=0, duration_sec=25.0)
            slice_bytes = slice_mp3.read_bytes()

            voice_checks: dict[str, object] = {}
            for accent in ("american", "british"):
                out_mp3 = OUT_DIR / f"{slug}-voice-{accent}.mp3"
                conv_bytes, _ext = await eleven.convert(
                    slice_bytes,
                    f"{slug}.mp3",
                    {
                        "target_accent": accent,
                        "accent_strength": 70,
                        "melody_preservation": 80,
                        "cadence_preservation": 85,
                    },
                )
                out_mp3.write_bytes(conv_bytes)
                voice_checks[accent] = _verify_audio(out_mp3)
                total_voice_sec += float(voice_checks[accent]["duration_sec"])  # type: ignore[index]
                print(f"[elevenlabs] {out_mp3.name}: {voice_checks[accent]}", file=sys.stderr)

        orig_check = _verify_audio(orig_m4a)
        paced_check = _verify_audio(paced_m4a)

        summary["discourses"][slug] = {  # type: ignore[index]
            "video_id": spec["video_id"],
            "vad_engine": vad_engine,
            "segment_timings": seg_timings,
            "orig": orig_check,
            "paced": {
                **paced_check,
                "duration_ms": paced_res.duration_ms,
                "lufs_integrated": paced_res.lufs_integrated,
                "segments_rendered": paced_res.segments_rendered,
                "time_map": paced_res.time_map,
            },
            "voice": voice_checks,
        }

    summary["total_chars_sarvam"] = total_chars
    summary["voice_clips_sec"] = round(total_voice_sec, 2)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
