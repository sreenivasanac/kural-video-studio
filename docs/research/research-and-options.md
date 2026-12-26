# YouTube & X Video AI App — Research & Architecture Brief

Prepared 2026-12-26 while you're travelling. Every number cites its source (Kosha MCP free search across 7,992 items, GitHub MCP live check on 2026-12-26, Exa web/docs search, Sthānika AI / Voice of India benchmarks, and local Mac inspection). No code, repo, or domain has been created yet.

## 1. Your Vision & Feasibility Snapshot

You want one video-centric tool covering YouTube and X videos across four pillars:

1. **Transcripts & AI summaries with full control** (Eightify / YouTubeTranscript.dev style, inspired by [@pranvtwt's post](https://x.com/pranvtwt/status/2128098883616075968)), as a Chrome/Comet extension with optional server upload.
2. **Indian code-mixed speech-to-text** for discourses like Dushyanth Sridhar and Swami Sarvapriyananda (English, Hinglish, Tanglish, Tamil, Hindi, Sanskrit).
3. **Natural faster playback / re-rendered video** (cutting pauses and adapting cadence so the speaker sounds naturally faster, rather than naive 1.5x–2x speed-up).
4. **Natural accent conversion** (and optionally re-rendering video with lip-sync on a GPU).

**What you already have on hand:**
- **Mac (local check, 2026-12-26):** Apple M4 Pro, 24 GB RAM, macOS 26.7.6. `ffmpeg` and `yt-dlp` are already installed. `ollama`, `lms` (LM Studio CLI), and `mlx_whisper` are not yet installed.
- **Cloud server (`hetzner-server.md`):** Hetzner CX33 (4 vCPU, 8 GB RAM, 75 GB disk, CPU-only) behind Cloudflare (100 s request timeout, 100 MB upload cap). Good for web app UI, API routing, and job queues — **not** for GPU lip-sync or long local CPU rendering.
- **Existing keys (`key-ledger.md`, names only):** Paid zero-training `GEMINI_API_KEY` (2026-12-24), `FISH_API_KEY` (2026-11-12), `OPENAI_API_KEY` (2026-11-12).

**Headline takeaway:** Nobody ships all four pillars together today. Combining them into a phased app — starting with transcripts, Indic code-mixed ASR, BYOK/local/ToS-safe models, and live smart pacing — is genuinely practical and cheap. Accent conversion and lip-sync are best handled as opt-in audio-first and GPU tiers rather than day-one dependencies.

---

## 2. Existing Products & Dec 2026 Pricing

*Source: Exa web search across vendor pricing pages and Dec 2026 comparisons.*

### Transcript & Summarization Tools

| Tool | Sources | Free Tier | Paid Pricing | What's Missing for You |
|---|---|---|---|---|
| **Eightify** | YouTube only | Reported 3/wk (30-min cap); some reads say 7-day trial only | $9.99/mo or $59.99/yr ($4.99/mo eff.) | No X video, no BYOK/local LLMs, no Indic ASR |
| **YouTubeTranscript.dev** | YouTube, IG Reels | 10–15 credits/mo (FAQ vs API page) | Lite $5/mo (100 cr), Basic $9/mo (1,200 cr), Pro $29/mo (5,000 cr), Business $79/mo (18,000 cr); PAYG 9,900 cr ($99 reg.) | Closed ASR; 1-hr uncaptioned video = 30 cr (1 cr / 2 min AI ASR). Has REST, CLI, MCP |
| **Supadata** | YouTube, **X**, TikTok, IG, FB, file URLs | 100 cr/mo | Basic $5/mo (annual, 300 cr), Pro $17/mo (3,000 cr), Mega $47/mo (30,000 cr) | Native caption = 1 cr; AI transcript = 2 cr/min; translation = 30 cr/min. Great fallback API for X/YT IP blocks |
| **NoteGPT** | YouTube, playlists | 15 quotas/mo | Pro $9.99/mo ($108/yr), Unlimited $29/mo, Max $99/mo | Study suite focus; no Indic code-mix or smart speed-up |
| **Glasp** | YouTube, web | 3 videos/day | Pro $15/mo ($12.50/mo yr), Unlimited $36/mo | Sends transcript to ChatGPT/Claude/Gemini tabs; no Indic ASR |
| **Summarize.tech** | YouTube | Few/day | $10/mo | Reported down (HTTP 503) in late 2026 |

### Natural Silence Removal & Pacing Editors

| Tool | Capabilities | Free Tier | Paid Pricing |
|---|---|---|---|
| **ChatCut Desktop** | Silences + context-aware fillers + retakes; calibrated presets (never 0.00 s: keeps 0.15–0.40 s breaths + micro-crossfades) | 5 hrs one-time (no watermark, 1080p) | Starter $25/mo ($252/yr, 10 hrs/mo) |
| **TimeBolt** | Acoustic silences + FastForward + offline filler removal (UMCHECK) | Watermarked | $17/mo, $97/yr, or $347 lifetime |
| **Recut** | Acoustic silences + on-device transcription & filler highlights | 3 full edits | $149 one-time desktop license |
| **Descript** | Word-gap shortening, filler removal, transcript timeline | 60 min/mo | Hobbyist $16/mo (annual)+ |

### Natural Accent Conversion, Dubbing & Lip-Sync

| Service | Capability | Pricing (Dec 2026) | Notes |
|---|---|---|---|
| **Krisp Accent Conversion** | Real-time (~180 ms) Indian/LatAm/Filipino/African English → North American English, keeping speaker voice | Free 60 min/day; Pro $8/mo (yr); Business $15/mo (yr, 4 hr/day); SDK usage-based | Audio-only; English-accented input |
| **Sanas** | Real-time accent translation (US/UK outputs) | Enterprise / custom | No self-serve indie API |
| **ElevenLabs Voice Changer v2** | Speech-to-speech 48 kHz with **Accent (0–100%)**, **Melody (0–100%)**, and **Cadence (0–100%)** sliders (US/UK/AU/CA/IN/NG/SC/ZA) | 1,000 cr/min (Starter $6/mo = 30k cr, Creator $22/mo = 121k cr, Pro $99/mo = 600k cr) | Strongest self-serve accent API |
| **ElevenLabs Dubbing / Lipsync** | Multi-speaker dubbing keeping M&E; Lipsync up to 60 min @ 1080p (3 GiB max) | Dubbing v1 $0.33/min (29 langs); v2/v2.5 $2.20/min (92 langs) | 6.7× price jump from v1 to v2.5 |
| **Sarvam Dub** | Speaker-preserving dubbing across 10 Indian langs + English with **native duration control** (shapes waveform to exact timing instead of stretching) | Not publicly listed in excerpt (verify in console) | Best architectural approach for Indic dubbing |
| **HeyGen Video Translate** | End-to-end translate + voice clone + lip-sync in one API call | PAYG $0.81/min (Speed), $1.50/min (Precision); Creator $29/mo, Pro $49/mo | Turnkey, pricey on 1–2 hr talks |
| **Sync Lipsync 2.0** | Re-animates mouth/jaw/teeth to custom audio | $3.00/min Standard, $5.00/min Pro (25 fps; 60 fps = 2.4×) | Best close-up fidelity; very expensive for long lectures |

---

## 3. Best Open-Source Repos (GitHub MCP, Live 2026-12-26)

| Area | Repo | Stars | Last Push | Licence | Fit / Limits |
|---|---|---|---|---|---|
| **Summary** | `steipete/summarize` | 6,924 | 2026-12-25 | MIT | Best base: CLI + Chrome side panel, YouTube/podcasts/pages, BYOK + Ollama |
| **Summary** | `nexmoe/VidBee` | 11,371 | 2026-12-24 | MIT | Desktop app for 1,000+ sites incl. X + local diarized transcription |
| **Summary** | `PaoloJN/recap` | 674 | 2026-11-11 | MIT | Closest Eightify-style extension; key moments, transcript works without key |
| **Summary** | `n4ze3m/page-assist` | 8,401 | 2026-12-20 | MIT | Reference Chrome extension pattern for local Ollama |
| **Summary** | `martinopiaggi/summarize` | 243 | 2026-12-25 | MIT | Python app covering YouTube, X, Instagram, TikTok, Reddit |
| **Indic ASR** | `AI4Bharat/IndicConformerASR` | 113 | 2025-06-20 | MIT | #1 open model: 600M multilingual across all 22 official langs (incl. Hindi, Tamil, Sanskrit) |
| **Indic ASR** | `udgamlabs/shruti` | 22 | 2026-12-13 | Apache-2.0 | ~30 MB per-language + English models incl. Hinglish, Tamil-En, Sanskrit-En; runs offline/in browser |
| **Indic ASR** | `hamzak-27/hinglish-cs-asr` | 0 | 2026-12-17 | MIT code / CC BY-SA weights | Duolect: Whisper large-v3-turbo tuned for Hinglish (13.81% WER claimed on MUCS 2021) |
| **Indic ASR** | `AI4Bharat/vistaar` | 102 | 2025-06-08 | MIT | IndicWhisper checkpoints (12 langs incl. Hindi, Tamil, Sanskrit) |
| **Pacing** | `WyattBlue/auto-editor` | 6,617 | 2026-12-26 | Unlicense | Best file-based silence/motion cutter |
| **Pacing** | `WofWca/jumpcutter` | 712 | 2026-10-02 | AGPL-3.0 | Live browser silence speed-up (~200 ms lookahead); note AGPL |
| **Pacing** | `vantezzen/skip-silence` | 472 | 2026-07-05 | MIT | Live silence skip with permissive licence |
| **Pacing** | `snakers4/silero-vad` | 10,996 | 2026-11-26 | MIT | Speech detection (beats raw dB thresholds when music/noise exists); ONNX |
| **Pacing** | `Signalsmith-Audio/signalsmith-stretch` / `waywardgeek/sonic` | 625 / 711 | 2026-10 / 2026-03 | MIT / Apache-2.0 | Pitch-preserving natural speech time-stretch |
| **Dubbing** | `jianchang512/pyvideotrans` | 20,232 | 2026-12-26 | GPL-3.0 | Full transcribe → translate → dub → subtitle pipeline |
| **Dubbing** | `Huanshere/VideoLingo` | 19,834 | 2026-12-26 | Apache-2.0 | High-quality subtitles + dubbing; **README warns mixed-language loses timing** |
| **Dubbing** | `R3gm/SoniTranslate` | 1,442 | 2026-12-25 | Apache-2.0 | Synced dubbing with speaker separation |
| **Voice** | `QwenAudio/CosyVoice` | 24,972 | 2026-12-11 | Apache-2.0 | Multilingual cloning TTS (verify Indic coverage) |
| **Lip-Sync** | `TMElyralab/MuseTalk` | 7,368 | 2026-12-17 | **Pure MIT** (code + weights) | 30+ fps real-time lip-sync, 6–8 GB VRAM, 256×256 face crop |
| **Lip-Sync** | `bytedance/LatentSync` | 6,465 | 2025-06-20 | Apache-2.0 code / OpenRAIL++ weights | Sharper 512×512 teeth, ~18 GB VRAM (needs 24 GB GPU); default InsightFace `buffalo_l` is non-commercial |

**Dead ends / caveats verified:** `Plachtaa/seed-vc` is archived (Apr 2025). `resemble-ai/chatterbox` README says retired Aug 2026 despite commits. Open-source direct accent conversion (`FAC-FACodec`, `SSAC`) is research-only — the practical open route is STT → voice-cloned/duration-controlled TTS.

**Clear product gap:** No existing tool combines Silero VAD + word timestamps + syllable-rate-adaptive speed curve for natural speed-up.

---

## 4. Relevant Finds From Your Kosha Bookmarks

*Source: Kosha MCP free search across 7,992 items ($0.00 spent). Claims come from the bookmarked posts themselves and should be tested on sample discourses before committing.*

- **Indic ASR & Language ID:**
  - **Kapture V3** (FonadaLabs, 2026-10-31): hosted Indic STT, 10 Indian langs + English, segment timestamps, ~$0.06/hr (verify Tanglish/Sanskrit).
  - **Shruti** (`@jiteshkprasad`, Nov 2026): 29.7 MB browser/offline code-mixed models (Telugu-En keeps English in English; Tamil-En, Sanskrit + 11 more). Tamil reports 38.5% FLEURS WER — test before relying on it for Tanglish.
  - **Kikiwake** (`shershah1024/haku-kikiwake`, Nov 2026): 52-language ID from 1.5 s audio in ~19 ms on M1 — ideal cheap router.
  - **SraVaani 1.0** (IISc/ARTPARK, 430M): open model, 14.50% Hindi WER on IndicVoices (corroborated by Sthānika AI).
  - **Sushrota** (`@prathoshap`, Aug 2026): open Sanskrit chant STT; see [Sanskrit AI collection](https://prathosh.in/sanskrit-complinguistics.html).
- **Indic Voice / Cloning / TTS:**
  - **pratidhvani** (`svayatta/pratidhvani`, Apache-2.0, Nov 2026): laptop-runnable accent-preserving cloning/dubbing (watermarked; Kannada tested so far).
  - **Vagdhenu** (`@prathoshap`): metre-aware Sanskrit chant TTS.
  - **Fish Audio S2.1 Pro** (Jul 2026): 5 s voice cloning with word-level pacing control.
  - **Verba-TTS-Indic-Zero** (7.6 MB browser Indic TTS), **Hima TTS nano**, **Maya-2**, **Sarvam 30B/105B + Bulbul + Mayura** (`Dear Comrade`), **Agaram 2.5B** (Tamil LLM).
- **Transcripts, Pacing & Patterns:**
  - `auto-editor` + `WhisperX` + `OmniVoice` (`@jowettbrendan`, Oct 2026).
  - `claude-video` (`@dr_cintas`, Jul 2026): free captions via `yt-dlp` first, Whisper only as fallback, scene-aware frames.
  - Local Wispr Flow clone (`@elliotarledge`, Nov 2026): fast ASR + small local cleanup LLM on Mac.
  - **Warning from your own bookmark:** `CLIProxyAPI` (`@hqmank`, Jul 2026) explicitly warns of users reporting account bans.

---

## 5. Indian Code-Mixed ASR Deep Dive (Dushyanth Sridhar & Swami Sarvapriyananda)

*Sources: Sarvam API Docs (`saaras:v4`, added Aug 18, 2026), Sthānika AI ("What It Actually Said", Sep 23–24, 2026, 357k+ IndicVoices utterances), Voice of India benchmark (arXiv Jul 2026, 536 hrs, OI-WER, via Inference Tribune Nov 18, 2026).*

| Model | Languages / Sanskrit | Code-Mix Support | Hindi Error | Tamil Error | Cost |
|---|---|---|---|---|---|
| **Sarvam `saaras:v4`** | 23 (22 Indic incl. **Tamil, Hindi, Sanskrit `sa-IN`** + Indian & Global English) | Dedicated **`codemix`** mode + up to 50 **`keyterms`** (Vedanta/Vaishnava terms!) + 2-hr batch API | 14.68% WER (IndicVoices) / 5.0 OI-WER (Sarvam Audio) | 14.2 OI-WER (Sarvam Audio) | ₹0.49/min (~$0.31/hr); ₹0.59/min (~$0.37/hr) w/ diarization |
| **Google Gemini 3 Pro / 3.5 Flash** | Broad multilingual incl. Hindi, Tamil, Sanskrit | Native multimodal (hears speech + reads slides) | 6.0 OI-WER | 15.7 OI-WER | Token-based (paid `GEMINI_API_KEY` already set) |
| **AI4Bharat IndicConformer (600M, MIT)** | 22 scheduled langs incl. Hindi, Tamil, Sanskrit | Writes English words in native script | **14.40% WER** / 8.2 OI-WER | 19.9 OI-WER | $0 API (self-hosted GPU/M4) |
| **ElevenLabs Scribe v2** | 100 langs (13 Indic; **no Sanskrit**) | Auto-detect | 7.7 OI-WER | 20.4 OI-WER | $0.20–$0.23/hr |
| **Kapture V3** (Kosha lead) | 10 Indic + English | Verify on Tanglish/Sanskrit | Claims 6.54% avg | Unverified | ~$0.06/hr |
| **Whisper Large-v3-Turbo** | 14/22 IndicVoices langs | Fails badly | **138.38% WER** (script drift) | Poor | $0 local |
| **Deepgram Nova 3** | 11/22 Indic (no Sanskrit/Malayalam) | Poor on Dravidian | 25.60% WER | **49.91% / 67.8% error** | ~$0.26–$0.31/hr |
| **OpenAI `gpt-4o-transcribe`** | Broad | Poor on Dravidian | Moderate | **64.2% error** | ~$0.36/hr |

**Why Sarvam `saaras:v4` stands out for your lectures:** `mode="codemix"` keeps English words in Latin script and Tamil/Hindi/Sanskrit words in native script; `keyterms` (up to 50 words per request) lets you preload terms like *Advaita, Brahman, Vishishtadvaita, Pasuram, Thiruppavai, Ramayana*; Batch API accepts up to 2 hrs per file with diarization. (Note: check whether `saaras:v4` returns word- vs chunk-level timestamps on your target audio — Sarvam's product page and API docs disagreed slightly.)

**Also watch:** YouTube `youtube-transcript-api` gets IP-blocked from cloud servers (confirmed by YouTubeTranscript.dev Nov 2026 test). Fetch captions inside the user's browser extension or local Mac `yt-dlp` first; use Supadata only as a server fallback.

---

## 6. Subscriptions, API Keys & Local Models (Late-2026 ToS Reality)

*Source: Exa web search (`cubebot` verified policy audit Nov 5, 2026, `bringyoursubs.com` Oct 3, 2026, Google Antigravity Terms §6 & FAQ, `amenophis1er/byok`).*

| Provider | Personal Subscription in 3rd-Party App? | Safe Official Path | Account Risk |
|---|---|---|---|
| **OpenAI (ChatGPT Plus/Pro)** | **YES (official since DevDay Sep 29, 2026)** | **Sign in with ChatGPT (SIWC)** "plan usage" for open-source & locally hosted apps; users cap weekly % in ChatGPT Settings → Usage | Low / sanctioned |
| **Anthropic (Claude Pro/Max)** | **No direct OAuth / token harvesting** | Run unmodified local `claude` CLI (`claude -p`) after user's own `claude auth login`, OR use Max/Ultra/Team monthly API credits via Console API key (added Oct 7, 2026) | High if extracting tokens / spoofing OAuth |
| **Google Antigravity** | **Explicitly NO** | Section 6 of Additional Terms & FAQ explicitly ban wrapping `agy -p` or Antigravity OAuth inside third-party apps. Use **`GEMINI_API_KEY`** from AI Studio (free tier + paid tier) | High (suspension risk) |
| **Ollama / LM Studio** | Local, credential-free | `OLLAMA_ORIGINS="chrome-extension://*"` or LM Studio "Enable CORS" toggle on M4 Pro | None |
| **Apple Foundation Models / MLX** | Local, credential-free (macOS 26.7.6) | Lightweight local Swift helper (`@byos/mlx-local` pattern); browser extensions cannot call it directly without a local companion | None |
| **Chrome Built-in AI (`gemini-nano`)** | Local, browser-only | Works in page context for short cleanup tasks; too small for deep 2-hr lecture synthesis | None |

---

## 7. Recommended 3-Phase Architecture

1. **Phase 1 — Daily Driver (Low Cost, High Utility)**
   - Chrome/Comet side-panel extension + lightweight local Mac daemon (and optional Hetzner web app for mobile sharing).
   - Ingestion: YouTube captions from the browser tab first → local `yt-dlp` audio for uncaptioned YT/X videos → Supadata fallback if server-side without a Mac.
   - Pluggable Indic ASR router: clean captions → **Sarvam `saaras:v4` (`codemix` + `keyterms`)** → Gemini 3.5 Flash/Pro (when slides matter) → local `IndicConformer` / `Shruti`.
   - Summaries, timestamps, chapters, custom prompts, Q&A, Kosha/Obsidian export using **BYOK + Sign in with ChatGPT + local `claude` CLI + Ollama/LM Studio/MLX**.
   - **Live browser smart pacing ($0):** Silero VAD / WebAudio pause compression + smooth pitch-preserving speed ramp (never clipping breaths to 0.00 s).
2. **Phase 2 — Rendered "Natural Faster" MP4 (Car & Mobile Friendly)**
   - `ffmpeg` + `auto-editor` + word timestamps: keep 0.15–0.35 s natural breaths with micro-crossfades, trim dead air/fillers, optional syllable-rate adaptive tempo curve (`signalsmith-stretch` / `sonic`) so fast passages slow down slightly and slow passages speed up naturally.
3. **Phase 3 — Accent Conversion & Opt-In GPU Lip-Sync**
   - Audio-first accent track: **ElevenLabs Voice Changer v2** (Accent/Melody/Cadence sliders) or **Krisp AC** for English accents; STT → **Sarvam Dub** / **Fish Audio S2.1 Pro** for Indic re-voicing.
   - Opt-in lip-sync video render: serverless pay-per-second GPU running **MuseTalk 1.5** (MIT, 6–8 GB VRAM, 30+ fps) or turnkey HeyGen/Sync API when close-up realism justifies the cost.
