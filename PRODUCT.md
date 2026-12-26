# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

React + Vite + Tailwind CSS + shadcn/ui (Base UI) + Animate UI / Motion (pnpm monorepo for responsive Web PWA and Chrome/Comet MV3 extension) with Python 3.12 (uv) FastAPI backend, local Mac M4 Pro daemon, and media worker.

## Users

Primary user is a bilingual/multilingual builder and lifelong learner watching long-form YouTube and X videos — especially Indian spiritual and literary discourses (e.g., Dushyanth Sridhar, Swami Sarvapriyananda mixing English, Tamil/Tanglish, Hindi/Hinglish, and Sanskrit) and tech talks — across Comet desktop and mobile phone while commuting or driving. Secondary audience: self-hosting open-source users (MIT) who want BYOK/local control over video transcripts, smart pacing, and voice tools.

## Product Purpose

Turn any YouTube or X video into an accurate multilingual transcript, customizable structured insight view, naturally faster listening/watching stream (live or car-ready M4A/MP4), and optional accent-converted or lip-synced audio/video — with full control over models, presets, and spend.

## Positioning

Unlike closed YouTube summarizers (Eightify, NoteGPT) or naive 2x playback tools, Kural Video Studio pairs an Indic code-mixed ASR router (`Sarvam saaras:v4` `codemix` + custom channel keyterm packs, Gemini, local `IndicConformer`) with a single shared media/transcript pipeline feeding three decoupled modes (`Read`, `Pace`, `Voice`), strictly ToS-safe BYOK/subscription/local LLM routing, and 3-layer progressive configurability.

## Operating Context

Comet/Chrome MV3 side panel beside YouTube and X for fast reading and $0 live smart pacing; responsive mobile-first Web PWA at `kural.pragnyalabs.com` (public landing page at `/`, login-gated Studio at `/app`) for car/commute listening and full rendering; hybrid compute auto-routing between local Apple M4 Pro (24 GB, macOS 26.7.6, over Tailscale) and Hetzner CX33 + pay-per-second cloud APIs/serverless GPU.

## Capabilities and Constraints

- **Three decoupled modes inside one modular workspace:**
  - `Read`: Transcript with script switcher (`Codemix`, `Native`, `Translit`, `English`), chapters, customizable structured summaries, Q&A, clickable timestamps.
  - `Pace`: Live browser smart pacing ($0, Silero VAD + pitch-safe speed ramp) plus rendered pause-cut MP4 and Car M4A / private RSS podcast feed ($0 local).
  - `Voice`: Audio-first accent conversion (`ElevenLabs Voice Changer v2` Accent/Melody/Cadence, `Krisp`, `Sarvam Dub`, `Fish Audio S2.1 Pro`) and opt-in serverless GPU lip-sync (`MuseTalk 1.5` MIT or `HeyGen`), strictly gated behind a 30-second sample preview + explicit dollar confirmation.
- **Confirmed v1 configurable features (7):** Channel presets & custom keyterm packs; custom summary prompt templates & views; toggleable feature modules per device; fine-grained pacing sliders & presets; car / audio-only fast export (M4A or private podcast feed); per-job cost cap & auto compute router (`Local M4 Pro via Tailscale → Hetzner/Cloud`); playlist & channel batch queue.
- **Deferred / undecided:** Obsidian & Kosha one-click export deferred past v1. Visual identity (palette, typography, motion grammar) to be locked in `DESIGN.md` after direction selection.
- **ToS & budget constraints:** Strictly ToS-safe model auth (BYOK API keys, official *Sign in with ChatGPT* plan usage, local unmodified `claude` CLI, Ollama/LM Studio, Apple Foundation Models / MLX; never Antigravity OAuth wrapping). Personal budget target <$15/mo. Hetzner CX33 is CPU-only behind Cloudflare (100 s timeout, 100 MB upload cap).

## Brand Commitments

Product name **Kural Video Studio** (`kural-video-studio`; Tamil *kural* = voice + concise wisdom *Thirukkural*; subdomain `kural.pragnyalabs.com`). Open-source MIT license. Design, animation, and UI building strictly use Gemini Neon Medium / High (`gemini-4-neon`). No visual palette or typography pinned yet.

## Evidence on Hand

Verified Dec 2026 research in `docs/research/research-and-options.md` and `docs/research/product-architecture-evaluation.md`; 6 inspected Mobbin references in `.impeccable/reference/mobbin.md` (with high-res images in `.impeccable/reference/images/`). No live customer metrics or testimonials exist yet — do not fabricate any.

## Product Principles

1. Calm defaults, deep configurability (3 layers: presets → per-video drawer → Settings & Module hub).
2. Ingest once, reuse everywhere (one cached media + word-timestamped transcript powers Read, Pace, and Voice).
3. Honest cadence over naive speed (preserve 0.15–0.40 s natural breaths and Indic terminology).
4. Zero surprise spend (local/browser $0 by default; explicit 30 s preview & dollar confirmation before paid APIs or GPU).
5. Strictly ToS-safe model freedom (BYOK, official Sign in with ChatGPT, local unmodified CLIs, local Ollama/LM Studio/Apple MLX).

## Accessibility & Inclusion

Mobile touch targets >= 44 px (critical for car/commute use), WCAG AA contrast, full keyboard navigation with visible focus rings, `prefers-reduced-motion` support, and clean Unicode rendering for Devanagari, Tamil, and Latin code-mixed scripts.
