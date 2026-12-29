# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Responsive Web PWA and Chrome/Comet MV3 extension (`pnpm` monorepo: React 19, Vite 8, Tailwind CSS 4, shadcn/ui on Base UI, Motion, Lucide) paired with a Python 3.12 (`uv`) FastAPI backend, SQLite (WAL), `pysilero-vad`, FFmpeg, and `yt-dlp` on Hetzner CX33.

## Users

Primary user: bilingual and multilingual lifelong learners watching long-form YouTube and X videos — especially Indian spiritual and literary discourses mixing English, Tamil/Tanglish, Hindi/Hinglish, and Sanskrit (e.g., Dushyanth Sridhar, Swami Sarvapriyananda) plus engineering and AI talks — on desktop browsers and mobile commutes. Secondary audience: self-hosting open-source users (MIT) who want BYOK and local model control over transcripts, smart pacing, and audio-track accent dubbing.

## Product Purpose

Turn any YouTube or X video into an Eightify-grade companion with crisp structured insights, clickable timestamped summary, viewer comments consensus, 4-script multilingual transcript, naturally faster listening/watching (live or rendered MP4 and Car M4A), and optional cost-gated audio-track accent dubbing — with full model freedom and zero surprise spend.

## Positioning

Unlike closed YouTube summarizers or naive 2x playback tools, Lucid pairs an Eightify-faithful 4-tab video companion with native Indic code-mixed ASR (`Sarvam saaras:v4` `codemix` + channel keyterms), zero-download captionless YouTube understanding (`Gemini` native YouTube URL), `$0/mo` self-hosted audio/video fetch (localhost Cloudflare WARP SOCKS5 + `bgutil-ytdlp-pot-provider` + Deno), breath-preserving natural pacing in the speaker's real voice, audio-track accent dubbing behind a mandatory 30 s preview + cost gate, and strictly ToS-safe BYOK/local/subscription model choice.

## Operating Context

- **Public showcase (`/`):** `https://lucid.pragnyalabs.com` (once Phase 3 deploys; v1 archived at git tag `v1-archive` stays live at `https://kural.pragnyalabs.com` until Phase 1 passes owner review and CodeRabbit Verify).
- **Signed-in Studio (`/app`):** Paste any YouTube or X URL to analyze, watch the real embedded video, switch tabs/models, render Natural Faster MP4/Car M4A, or run gated Accent Dub.
- **Chrome / Comet MV3 extension:** `380 px` side panel directly beside YouTube and X videos mirroring the 4 tabs + `$0` live Natural Pace + `"Open in Lucid ↗"`.
- **Mobile Car Listen & Private RSS (`/app/car`):** Glanceable commute player (`>= 48 px` touch targets, Media Session API, offline cache) backed by a `-16 LUFS` Car M4A private podcast RSS feed.
- **Server:** Shared Hetzner CX33 (4 vCPU, 8 GB RAM, CPU-only, behind Cloudflare orange-cloud proxy with 100 s request timeout and 100 MB upload cap).

## Capabilities and Constraints

1. **Eightify-grade 4-tab video companion:**
   - **Insights:** `Insightful`/`List`/`Detailed` style, format, and depth dropdowns, grouped topic headings, and inline highlighted key phrases.
   - **Timestamped Summary:** Bold TL;DR lead + clickable blue timestamps that seek the real embedded player.
   - **Top Comments:** AI `TLDR` viewer consensus + top real YouTube comments via free YouTube Data API v3.
   - **Transcript:** Clean clickable timestamped paragraphs + 4-script switcher (`Codemix · Native · Translit · English`) for Indic code-mix.
2. **Captionless fallback & Indic ASR:** Gemini native YouTube URL (`file_uri` / Interactions API, zero download, zero bot blocks) + Sarvam `saaras:v4` `codemix` with channel keyterm packs + `$0/mo` Hetzner localhost Cloudflare WARP SOCKS5 (`127.0.0.1:40000`) + native Deno `bgutil-ytdlp-pot-provider` (`127.0.0.1:4416`) + Deno JS runtime for unauthenticated `yt-dlp` (never sending personal cookies over WARP) + optional `LUCID_YTDLP_PROXY_URL` proxy slot + direct upload fallback.
3. **Model & key freedom (strictly ToS-safe, deployment-aware):** Inline model picker per video; BYOK API keys (`Gemini`, `OpenAI`, `Anthropic`, `Sarvam`, `ElevenLabs`, AES-256-GCM encrypted at rest with a dedicated vault key). On **local self-hosts**, unmodified local `claude` CLI, `Ollama`/`LM Studio`, and official `Sign in with ChatGPT` (dynamic registration) are enabled. On **hosted** (`lucid.pragnyalabs.com`), `claude` CLI and arbitrary `localhost` endpoints are disabled, `Ollama`/`LM Studio` work only via admin-allowlisted private/Tailscale URLs, and `Sign in with ChatGPT` waits on OpenAI hosted eligibility and granted scopes. Never Antigravity OAuth wrapping.
4. **Natural Faster Video:** On direct `<video>` (cached media/uploads) and inside the Chrome/Comet extension on `youtube.com`/`x.com`, instant `$0` live pitch-preserving Natural Pace runs directly on the player. Inside Studio's cross-origin YouTube iframe embed, live pacing uses supported player rates (`getAvailablePlaybackRates()`) and skips long pauses (`>= 1.5 s`) once a timing map exists (X embeds offer cached/rendered media instead). One-click **"Render Faster MP4"** cuts silence/dead air (`0.15–0.50 s` pause floor) and naturally time-stretches the speaker's real voice everywhere — never robotic 2x, never a fake voice.
5. **Car Listen & Private Podcast RSS:** Two-pass `-16 LUFS` Car M4A export, dedicated mobile Car Listen mode (`>= 48 px` touch targets, Media Session API, offline cache), and Private Podcast RSS feed (`/rss/{token}.xml` + token-scoped enclosures for podcast apps).
6. **Audio-track Accent Dubbing & Natural Re-Voicing (NO GPU lip-sync):** Audio-track Accent Dub synced over the video strictly behind a backend-enforced, atomically consumed preview + explicit dollar confirmation gate (real provider audio — never browser `speechSynthesis`!), chapter-range dubbing, and `$5.00` per-job / `$15.00/mo` caps. **Primary locked providers (owner-selected 2026-12-28):**
   - **Fish Audio `s3-pro`** (`FISH_API_KEY` ready in `.env`): `$15/1M UTF-8 bytes ≈ $0.77–$0.87/hr`, tied #1 Speech Arena, 95.8% #1 pronunciation accuracy, 68 langs, 2M+ voices, 10 s instant voice cloning, `$0` `s3-pro-free` dev tier.
   - **Sarvam AI** (`SARVAM_API_KEY` ready in `.env`): **`bulbul:v4-flash`** (`200+` personas, `₹2/1k chars ≈ $1.40/hr`), **`bulbul:v3`** (`37` CER-rated Indian voices: `mani`, `priya`, `ishita`, `ratan`, `shubh`, `ashutosh`, `anand`, `kabir`), and **Sarvam Dubbing API** (`POST /dubbing/jobs`, `editor_flow: false`, `₹40/min`, voice-cloned Indic translation).
   - **Optional BYOK slots (not primary defaults):** ElevenLabs Voice Changer v2 / Eleven v4 (permanent **Infinity voices**, replacing retiring `George` expiring Dec 31, 2026), Gemini `3.8-flash-tts` / `3.8-flash-lite-tts` (`GET /v1beta/voices` 2,000+ accent library), and Cartesia Sonic 3.6 (`~$2.20–$3.00/hr`).
   - **Excluded:** OpenAI `tts-1`/`tts-1-hd`/`gpt-4o-mini-tts` (shutting down Jan 6, 2027), Hume Octave 2 (#51 Arena, pricey sub), Krisp Accent Conversion (Enterprise-only), and GPU lip-sync / Modal.
7. **Playlist / Channel Batch Queue & Saved Channel Presets:** Accessible cleanly via progressive disclosure without cluttering the primary video workspace, with mandatory **batch total cost confirmation** before queued paid jobs run.
8. **Chrome / Comet MV3 Extension:** Responsive `320–500 px` side panel beside YouTube & X mirroring Eightify's 4-icon bar + `$0` live Natural Pace on the page `<video>` + `"Open in Lucid ↗"`.
9. **X/Twitter Video Honesty:** Fetched X media plays directly in Lucid's `<video>` player beside the clickable source link (fallback to X embed with plain-text timestamps if fetch is unavailable); comments show `"Comments aren't available for X videos"`.

## Pre-login Homepage (`/`)

Plain-English 3-second explanation with zero developer jargon, a **real embedded public YouTube player** above the fold right beside interactive **Insights**, **Timestamped Summary**, **Top Comments**, **Transcript**, **Natural Pace A/B**, and **Accent Dub** sample, clickable source YouTube link, and clear **`Install Chrome Extension`** and **`Sign in to paste any URL`** CTAs.

## Brand & Harness Commitments

- **Product name, repo & license:** **Lucid** (`sreenivasanac/lucid`, public MIT, target domain `https://lucid.pragnyalabs.com`; v1 preserved at git tag `v1-archive`).
- **Harness & model profile:** Default cross-vendor v19 harness (`harness: "full"`, `models: "default"`, `designIn: "html"`, `stages.verify: true` with Carrots approved): Gemini Neon explores/plans/tests/Review 2, Claude Opus 5.6 designs & builds, GPT-6.3 Astra runs Review 1. Mandatory owner review and real verification proofs after every phase.
- **Visual identity:** **Locked — `B · Midnight Cine` with Dark / Light mode toggle** (slate-indigo dark studio + high-contrast daylight mode toggle for Car Listen and sunny rooms; `56 px` left icon rail, interactive silence-cut waveform & chapter scrubber, jade-teal highlights + champagne-gold quote accents, cyan timestamps; `Sora` / `Public Sans` / `Fira Code` / `Noto Sans Tamil` / `Noto Sans Devanagari`). To be formalized in `DESIGN.md` in Phase 1.

## Evidence on Hand

- Four Eightify reference screenshots supplied by Sreenivasan (Insights, Timestamped Summary, Top Comments, Transcript).
- Nine Mobbin reference screens saved locally in `.impeccable/reference/mobbin.md` (outside git).
- Verified live Sarvam `saaras:v4` spike (`$0.009905` total across 3 real public YouTube excerpts) and M4 Pro `pysilero-vad 3.4.1` smoke render (`-16.33 LUFS`, `346x` realtime) in `docs/research/sarvam-spike-results.md`.
- Verified embeddable public YouTube IDs via oEmbed on 2026-12-28: `R3No-fFeiKs`, `kRVveygyTfw`, `G320aawWnH4`, `zjkBMFhNj_g`, `aircAruvnKk`, `LCEmiRjPEtQ`.
- No live customer metrics or testimonials exist — never fabricate any.

## Product Principles

1. **Real media, never theater:** Always embed real YouTube/X players with clickable source links; never ship fake placeholder rectangles, hardcoded `demo-*` ingest outputs, or silent timers.
2. **Eightify-fast clarity, deep configurability:** Calm 4-tab primary workspace with progressive disclosure (presets → per-video drawer → Settings hub).
3. **Ingest once, reuse everywhere:** One cached metadata/transcript/media record powers Insights, Summary, Comments, Transcript, Natural Pace, Car Listen, and Accent Dub.
4. **Honest cadence over robotic speed:** Preserve natural breaths (`0.15–0.50 s` configurable pause floor) and Indic terminology in the speaker's real voice.
5. **Zero surprise spend across every paid API:** `$0` local/live defaults, one paid Sarvam ASR pass per video (other scripts derived lazily on tab open), per-ingest estimate confirmation above `$0.25`, mandatory batch total confirmation, `$5.00` per-job & `$15.00/mo` caps, and explicit upfront preview price (`~$0.06` for 30 s ElevenLabs preview) + backend-enforced confirmation before full dubbing.
6. **Strictly ToS-safe model freedom:** BYOK, official `Sign in with ChatGPT`, unmodified local `claude` CLI, `Ollama`, and `LM Studio` only.

## Accessibility & Inclusion

Mobile Car Listen touch targets `>= 48 px` (minimum `44 px` on all touch surfaces), WCAG AA contrast, full keyboard navigation with visible focus rings, `prefers-reduced-motion`, clean Unicode rendering for Tamil, Devanagari, and Latin code-mixed scripts, and `Cache-Control: no-transform` on HTML responses.
