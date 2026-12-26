# Live Sarvam saaras:v4 and M4 Pro pacing spike results

Measured on 2026-12-26 on MacBook M4 Pro (`24 GB`, macOS `26.7.6`, FFmpeg `9.1`, `pysilero-vad 3.4.1`) against real public YouTube excerpts. Total estimated Sarvam spend: **$0.009905** (hard cap: `$0.10`).

## Sarvam saaras:v4 ASR results

Mode: `codemix`. Keyterms: 40-term domain packs (`VAISHNAVA_TAMIL_TERMS` for Dushyanth Sridhar, `ADVAITA_VEDANTA_TERMS` for Swami Sarvapriyananda), sent as JSON-encoded array strings on REST multipart and JSON lists inside `job_parameters` on Batch.

| Clip | Route | Duration | Latency | Detected lang | Granularity | Timed / total words | Null words | Est. cost | Keyterms matched |
| --- | --- | ---: | ---: | --- | --- | ---: | ---: | ---: | --- |
| Dushyanth Sridhar (`R3No-fFeiKs`, `01:00-01:25`, Tanglish/English + Tamil) | REST | 25 s | 2.60 s | `en-IN` | `word` | 46 / 46 | 0 | $0.002153 | none in window |
| Dushyanth Sridhar (`G320aawWnH4`, `02:00-02:45`, Tamil Upanyasam) | 5-step Batch (`AWS`) | 45 s | 8.64 s | `ta-IN` | `word` | 83 / 83 | 0 | $0.003876 | none in window |
| Swami Sarvapriyananda (`kRVveygyTfw`, `05:00-05:45`, English + Sanskrit) | 5-step Batch (`AWS`) | 45 s | 8.64 s | `en-IN` | `word` | 111 / 111 | 0 | $0.003876 | `Advaita` |

### Verified live API details

1. Both REST and Batch returned 100% timed words (`0` nulls across all `240` words), enabling direct word-level click-to-seek and Tier C adaptive cadence curves without needing local forced alignment on these clips.
2. Live Batch jobs used `storage_container_type: "AWS"` for presigned upload and download URLs. The adapter handles both AWS and Azure (`x-ms-blob-type: BlockBlob`) container types without sending `api-subscription-key` to presigned URLs.
3. REST response keys: `language_code`, `language_probability`, `request_id`, `transcript`, `words`.
4. Batch response keys: `audio_hash`, `audio_mime`, `diarized_transcript`, `job_id`, `language_code`, `language_probability`, `request_id`, `timestamps`, `transcript`, `words`.
5. On `R3No-fFeiKs` (`01:00-01:25`), `codemix` output romanized the quoted Tamil/Sanskrit terms inline with English (`"katru karavai kanangal pala"`, `"Asangheya kalyana guna ganaam tells Bhagavat Ramanuja"`).
6. On `G320aawWnH4` (`02:00-02:45`), `codemix` emitted 623 Tamil Unicode characters with idiomatic spoken morphology (`"மார்கழின்னு சொன்னதுனால..."`). Because `VAISHNAVA_TAMIL_TERMS` stores romanized terms (`"Margazhi"`), exact case-insensitive substring matching did not catch native-script occurrences. Adding native-script aliases to keyterm packs improves recall tracking.

## M4 Pro Silero VAD and Car M4A smoke render

Source: `G320aawWnH4` (`02:00-02:45`, 45 s Tamil Upanyasam). Config: `base_speed=1.25`, `pause_floor_ms=250`, `silence_speed=3.0`.

| Metric | Measured value |
| --- | --- |
| Hardware encoder detected | `h264_videotoolbox` (`true`) |
| VAD engine | `pysilero_vad` (ONNX, zero torch) |
| VAD processing time | `0.13 s` (`346x` realtime) |
| Speech intervals detected | `11` |
| Rendered segments (coalesced) | `41` |
| Original duration | `45,000 ms` |
| Planned paced duration | `34,742 ms` |
| Actual rendered duration | `35,000 ms` |
| Pre-calibration drift | `258 ms` (`0.74%`, ~6.3 ms per segment boundary) |
| Time saved | `22.22%` |
| Render wall time (incl. `loudnorm` + `ffprobe`) | `1.049 s` (`43x` realtime) |
| Output size (`64 kbps` AAC-LC) | `287,104 bytes` |
| Integrated loudness | `-16.33 LUFS` (target `-16.0 LUFS`) |

### Engineering takeaways folded into Milestone 2

- Homebrew FFmpeg `9.1` dropped `-filter_complex_script`; `kural_pacing.renderer` now uses `-/filter_complex <file>`.
- Multi-segment `atrim`/`atempo` framing added ~6.3 ms per segment boundary (`258 ms` over `41` segments). `_calibrate_time_map()` proportionally rescales paced anchors to the probed output duration when cumulative drift exceeds `20 ms`, keeping transcript click-to-seek aligned while preserving strict monotonicity.
