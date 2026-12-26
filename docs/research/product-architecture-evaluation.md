# Product & UX Architecture Evaluation — YouTube & X Video AI Studio

Prepared 2026-12-26 after reviewing your 6 Plannotator Inbox decisions and your follow-up guidance on first-principles product design, configurability, and model selection.

## 1. Locked Decisions & Project Guardrails

From your Inbox reply (`msg_01MASS7YJYVCDSRE2ZS0Z677ZB`):

- **Scope:** Full 3-pillar studio (evaluated from first principles below so UX stays calm and modular).
- **Form factor & compute:** Hybrid Chrome/Comet extension + responsive web app/PWA supporting both your local Mac M4 Pro (24 GB) daemon and a Hetzner/cloud backend.
- **Indic code-mixed ASR:** Pluggable provider router (free YouTube captions → Sarvam `saaras:v4` `codemix` + keyterms / Gemini / local `IndicConformer` / Kapture V3).
- **LLM subscriptions & local models:** Strictly ToS-safe only (BYOK API keys, official *Sign in with ChatGPT* plan usage, unmodified local `claude` CLI, Ollama/LM Studio, Apple Foundation Models / MLX — no Antigravity OAuth wrapping).
- **Speed-up & accent depth:** Tiered — live browser smart pacing ($0) → local rendered pause-cut MP4/M4A ($0) → audio-first accent track + opt-in GPU lip-sync (`MuseTalk 1.5` MIT or HeyGen).
- **Audience & repo:** Personal tool first, public open-source GitHub repo (MIT), low BYOK/API budget (<$15/mo).

**Durable project rules added from your latest chat message:**

- **Design, animation & UI model policy:** Use **Gemini Neon Medium / Gemini Neon High** (`gemini-4-neon`). Do **not** use Opus 5.6 or Astra.
- **Configurability-first principle:** Favor user-configurable options (providers, prompts, presets, pacing parameters, compute targets, and visible modules) without cluttering everyday screens.

---

## 2. First-Principles Product & UX Evaluation: 1 App vs. 2 Apps vs. Monolithic

You asked whether all four requested capabilities belong in one app, two separate apps/subdomains, or multiple subfeatures. Evaluating by **jobs-to-be-done, shared data pipelines, latency, cost, and cognitive mode** makes the boundary very clear:

### Cognitive modes & coupling

| Pillar | User Mindset & Job | Shared Pipeline Dependencies | Latency & Typical Cost (60 min) |
|---|---|---|---|
| **Read** (Transcripts, Indic ASR, Summaries, Q&A) | Calm, fast, text-first skimming and study | URL ingestion, caption/audio download, word-timestamped ASR, speaker/chapter map | Seconds to ~2 min · $0–$0.31 |
| **Pace** (Live Smart Pacing + Pause-Cut MP4 / Car M4A) | Consume the talk naturally faster while watching or driving | **Same** downloaded audio/video, **same** word timestamps (so cuts never clip Tamil/Sanskrit words), **same** chapters | Instant live / 1–3 min local render · $0 |
| **Voice** (Accent Conversion + Optional GPU Lip-Sync) | Re-hear a talk in another accent, or render a new lip-synced video | **Same** media, verified transcript, and chapter ranges (so you can preview 30 s or run only Chapters 2–4) | 3–15 min async · $0 compute up to ~$10–$90 API |

### Why splitting into 2 separate apps/subdomains hurts UX more than it helps

- **Breaks the core Read → Pace loop:** The moment you finish skimming a 90-minute Swami Sarvapriyananda or Dushyanth Sridhar summary, the natural next click is *"Play naturally faster"* or *"Send car audio to phone."* Putting Pace on a different app/subdomain forces either double downloads or awkward cross-app handoffs.
- **Duplicates setup & friction:** Two subdomains mean two mobile home-screen PWAs, duplicated API keys / *Sign in with ChatGPT* / local Mac daemon pairing (unless you build extra shared SSO infrastructure), and a harder `docker compose` setup for an open-source MIT project.
- **Still shares the backend:** Both apps would ingest the exact same YouTube/X URLs and Sarvam transcripts anyway.

### Why a monolithic all-in-one side panel also fails

- A Chrome/Comet side panel beside YouTube/X must feel **Eightify-fast and calm** at ~380 px wide.
- Stuffing GPU lip-sync job queues, accent strength sliders, and render timelines into the browser sidebar ruins daily reading and creates accidental spend risk.

### Recommended Architecture — Option A: One Modular App + Slim Extension (1 Repo, 1 Subdomain)

Keep **one repo, one subdomain (`<name>.pragnyalabs.com`), one shared backend/data model**, and separate the **UI surfaces** by cognitive mode:

1. **Chrome / Comet Extension (Slim Daily Driver)**
   - **Read:** Instant transcript, `codemix`/script toggle, structured summaries, clickable timestamps, quick Q&A, Obsidian/Kosha export.
   - **Live Pace ($0):** Instant Silero VAD / WebAudio pause compression + pitch-safe speed ramp right on the YouTube/X `<video>` element.
   - **Clean handoff:** One **"Open in Studio ↗"** button for heavy rendering, accent conversion, or editing. No GPU queues or cluttered knobs in the sidebar.
2. **Responsive Web App & Mobile PWA (`<name>.pragnyalabs.com`)**
   - Single icon on your phone (share YouTube/X links straight to it while travelling).
   - Every video opens one calm workspace with **3 distinct, progressive mode tabs**:
     - **`Read`** — transcript, script switcher (Devanagari/Tamil/Latin/English), summaries, chapters, Q&A, export.
     - **`Pace`** — smart player + 1-tap **"Render Natural Faster MP4 / Car M4A"** with configurable pause floor, breath padding, filler trimming, and adaptive tempo curve.
     - **`Voice`** — audio-first accent conversion + optional GPU lip-sync (`MuseTalk 1.5` MIT or HeyGen), strictly gated behind a **30-second sample preview + explicit dollar estimate confirmation**.
3. **Decoupled Monorepo Packages (Easy Future Split)**
   - `packages/core` — ingestion (`yt-dlp`, caption capture, Supadata fallback), ASR router, ToS-safe LLM router, presets/config schema.
   - `packages/pacing` — Silero VAD, `auto-editor`, `sonic`/`signalsmith-stretch`, breath-safe pause compressor, M4A/MP4 export.
   - `packages/voice` — ElevenLabs Voice Changer v2 / Krisp / Sarvam Dub / Fish Audio S2.1 Pro, optional `MuseTalk 1.5` / HeyGen lip-sync worker.
   - `apps/extension` (Chrome/Comet MV3), `apps/web` (responsive PWA), `apps/daemon` (optional local M4 Pro runner over Tailscale).
   - If **`Voice`** ever grows into a standalone product later, it already lives in its own package and can mount on a second subdomain with zero rewrite.

### Side-by-Side Comparison

| Criterion | A · One modular app + slim extension (1 subdomain) | B · Two separate apps / subdomains | C · Monolithic all-in-one |
|---|---|---|---|
| Extension speed & calmness | Fast (Read + live $0 Pace only) | Fast (Reader only) | Cluttered sidebar |
| Single-URL Read → Pace → Voice flow | Seamless (shared media & transcript) | Split across two URLs/apps | Seamless but noisy |
| Paid GPU / accent cost isolation | Dedicated `Voice` tab + 30 s preview gate | Separate app boundary | Mixed with daily controls |
| Mobile PWA experience | One icon on phone | Two icons to manage | Overwhelming on 390 px |
| Settings, auth & self-hosting | One Settings hub, one `docker compose` | Duplicated auth/keys or extra SSO | One hub, messy layout |
| Future split flexibility | High (`packages/voice` decoupled) | Already split upfront | Low (tightly coupled) |

---

## 3. Three-Layer Progressive Configurability Blueprint

Because you want things highly configurable **without** making everyday use exhausting, every setting belongs in one of three layers:

### Layer 1 — Calm Defaults (Everyday Surface)
- One-tap presets at the top of each video:
  - *Quick Summary* (free captions → fast bullets + timestamps)
  - *Vedanta / Tamil Discourse* (Sarvam `saaras:v4` `codemix` + custom keyterm pack + quote-preserving summary)
  - *Natural Fast 1.35x* (pause floor `0.22 s`, breath-preserving ramp, pitch-safe)
  - *Car Audio* (pause-cut M4A ready for offline phone listening)
  - *Clearer Accent* (30 s preview first, audio-first)

### Layer 2 — Contextual Drawer (Per-Video Overrides)
- Slide-over drawer (or bottom sheet on mobile) that overrides only the current video without touching global defaults:
  - ASR engine & language/script output (`codemix`, native, translit, English)
  - Summary template & target LLM
  - Pause floor (`0.15–0.50 s`), breath padding, filler trim toggle, adaptive speech-rate curve
  - Chapter / timestamp range selector (save money by processing only key segments)
  - Accent target & strength sliders (`0–100%`)

### Layer 3 — Settings & Module Hub (Power-User Control Center)
- **Module toggles per device:** Show or hide `Read`, `Live Pace`, `Render MP4`, `Accent`, and `Lip-Sync` independently on desktop extension vs. web/mobile PWA.
- **Channel & topic presets + keyterm glossaries:** Auto-match channels (e.g., Dushyanth Sridhar → Sarvam `codemix` + Vaishnava/Tamil keyterms; Swami Sarvapriyananda → Sarvam `codemix` + Advaita Vedanta keyterms; English tech talks → free captions + local/ChatGPT summary).
- **Pluggable provider routers & fallbacks:** Separate ordered chains for ASR, LLM, Pacing, Accent/TTS, and Lip-Sync.
- **Compute target & cost safety:** `Auto (Local M4 Pro via Tailscale → Cloud fallback)`, `Local Only`, or `Cloud Only`, plus hard per-job dollar confirm threshold.
- **Custom prompt templates & export targets:** Markdown, SRT/VTT/JSON, Obsidian vault note, Kosha item, Car M4A, or private podcast RSS feed.

---

## 4. Next Steps After Your Reply

Once you answer the 3 Inbox cards (Architecture, v1 Configurability priorities, and Project Name shortlist):

1. Check final selected name(s) and create the project folder, git repo (`MIT`), and `~/.agents/projects/<name>/preferences.md` locking **Gemini Neon Medium/High** for design, animation, and UI work.
2. Run Impeccable `init` (`PRODUCT.md`) + Mobbin reference search + Impeccable visual directions and working HTML prototypes (**on Gemini Neon Medium/High** — no Opus 5.6 or Astra).
3. Open the full architecture spec + visual prototypes in Plannotator review over Tailscale before writing application code.
