# Kural Video Studio

Kural Video Studio turns long-form YouTube and X videos into code-mixed transcripts, structured summaries, natural breath-preserving Car M4A and MP4 pacing, and opt-in voice conversion. It is built for listeners who follow multilingual Indian discourses (English, Hinglish, Tanglish, Tamil, Hindi, and Sanskrit) and want control over models, pacing, privacy, and spend.

- Web app (planned production address, M4): `https://kural.pragnyalabs.com`
- Source code: `https://github.com/sreenivasanac/kural-video-studio`
- Browser extension: unpacked Chrome and Comet MV3 side panel in `apps/extension/dist`

## Screenshots

All screenshots below show synthetic sample discourse data.

| Landing page | Studio Read (desktop) |
| --- | --- |
| ![Kural Video Studio landing page with interactive multi-script demo and cadence preview](docs/screenshots/landing-desktop.png) | ![Kural Studio Read workspace showing synchronized transcript, source monitor, and Discourse Study Notes summary](docs/screenshots/studio-read-desktop.png) |
| **Studio Pace (desktop)** | **Studio Voice (desktop)** |
| ![Kural Studio Pace workspace with breath-preserving sliders, queued Car M4A jobs, and private RSS feed](docs/screenshots/studio-pace-desktop.png) | ![Kural Studio Voice workspace showing mandatory 30-second sample preview and explicit dollar confirmation gate](docs/screenshots/studio-voice-desktop.png) |

| Studio Read (390px phone) | Car Listen (390px phone) | Chrome / Comet side panel (380px) |
| --- | --- | --- |
| ![Kural Studio Read view on a 390px phone screen with mobile mode strip and transcript rows](docs/screenshots/studio-read-mobile.png) | ![Kural Studio Car Listen view on a 390px phone screen with large play and skip controls](docs/screenshots/studio-car-mobile.png) | ![Kural 380px Chrome and Comet MV3 side panel in Read mode with Tamil and English transcript cues](docs/screenshots/extension-sidepanel.png) |

## Features

- Read workspace with four script views (`codemix`, `native`, `translit`, `english`), clickable timestamp rows, structured summaries, chapters, keyterm packs, grounded Q&A, SQLite FTS5 search, and Markdown, SRT, VTT, and JSON exports.
- Indic ASR router supporting free YouTube and X caption capture first, then pluggable adapters for Sarvam `saaras:v4` (`codemix`, REST up to 30 s, Batch up to 2 hours, up to 50 keyterms per request), Gemini, local AI4Bharat IndicConformer, Shruti, and Kapture V3.
- Strictly ToS-safe LLM router restricted by an allowlist and CI test to official BYOK API keys (OpenAI, Anthropic, Gemini, OpenRouter), official Sign in with ChatGPT PKCE, unmodified local `claude -p`, Ollama, LM Studio, and macOS Apple Foundation Models / MLX.
- Natural pacing across three tiers: live browser pitch-safe silence ramping at $0 inside the Chrome and Comet extension, rendered breath-preserving MP4 and `-16 LUFS` Car M4A exports with a private token-gated podcast RSS feed, and syllable-rate adaptive tempo planning.
- Isolated `kural_voice` package and Voice tab supporting ElevenLabs Voice Changer v2, Sarvam Dub, Krisp Accent Conversion, Fish Audio S2.1 Pro, and opt-in serverless GPU lip-sync (`MuseTalk 1.5` or HeyGen). Full paid renders require a completed 30-second preview asset, a signed 15-minute one-time confirmation token, and a SQLite `CHECK` constraint enforcing both columns.
- Seven configurable v1 areas across three layers (system defaults, global settings, channel presets, quick presets, and per-video overrides): channel presets and keyterm packs, prompt templates, per-device module visibility (`extension_desktop`, `web_desktop`, `pwa_mobile`), fine-grained pacing sliders, Car M4A and RSS export settings, per-job cost caps with hybrid compute routing, and playlist/channel batch queues.

Obsidian and Kosha one-click exports are deferred past v1.

## Status

Milestones 1, 2, and 3 are complete and verified locally. WebAuthn passkeys, production Argon2id hardening, and Hetzner server deployment remain for Milestone 4.

Verified in Milestone 3 (building on Milestones 1 and 2):

- Backend tests and contract: `uv run pytest -v` passed 74/74 tests (including playlist expansion, `BatchQueueWorker` retries and budget caps, Gemini inline and resumable Files API audio ASR with `ACTIVE` polling, `MAX_TOKENS`/incomplete JSON rejection, and DELETE cleanup, graceful Kikiwake language router fallback, live mocked `kural_voice` HTTP adapters for ElevenLabs v2 with 5-minute chunking, Sarvam Dub and Fish Audio full-text chunking, Krisp, MuseTalk 1.5, and HeyGen submit/poll/download with preview clip guard, `/api/voice/assets/*` traversal protection, CAS + atomic budget reservation in `kural_voice`, and daemon DB rollback cleanup). `uv run ruff check .` reported 0 errors; `openapi.json` exports OpenAPI 3.1.0 with 60 paths.
- macOS 26 Swift bridge (`native/kural-apple-bridge/`): `swift build` succeeded and `swift test` passed 4/4 Swift Testing tests covering constant-time bearer auth, HTTP request parsing, loopback routing, and `FoundationModelsResponder` availability probing.
- TypeScript and builds: unified `pnpm run typecheck` and `pnpm run build` passed across `packages/shared-types`, `packages/ui`, `apps/web`, and `apps/extension`.
- Frontend unit tests: `pnpm run test:web` passed 8/8 Vitest tests; `pnpm run test:ext` passed 18/18 Vitest tests.
- Live full-stack Playwright and Impeccable check: Playwright against live `kural_api` (`127.0.0.1:8080`, temporary SQLite DB, `$0` API spend) and `@kural/web` preview (`127.0.0.1:4173`) passed desktop (`1440x900`) and phone (`390x844`) checks on `/app?mode=voice` (live preview asset served HTTP `200` in `<audio>`, cost-cap guard active) and `/app?mode=queue` (create, pause, resume), with `0` console errors, `0` page errors, `0` HTTP `>=400` responses, and `0` horizontal overflows. `impeccable detect --json` returned `[]` on both `/app?mode=voice` and `/app?mode=queue`.

Earlier verified milestones:

- Live Sarvam `saaras:v4` spike ([results](docs/research/sarvam-spike-results.md)): 3 real YouTube clips (`R3No-fFeiKs` 25 s Tanglish REST in 2.60 s with 46/46 timed words, `G320aawWnH4` 45 s Tamil Upanyasam 5-step Batch on AWS in 8.64 s with 83/83 timed words, and `kRVveygyTfw` 45 s English and Sanskrit 5-step Batch on AWS in 8.64 s with 111/111 timed words). Total estimated cost: `$0.009905`, with `0` null word timestamps across `240` words.
- M4 Pro pacing render smoke (`G320aawWnH4` 45 s excerpt, `base_speed=1.25`, `pause_floor_ms=250`, `silence_speed=3.0`): `h264_videotoolbox` detected, `pysilero_vad` ran in `0.13 s` (`11` speech intervals), Car M4A rendered in `1.049 s` (`45,000 ms` to `35,000 ms`, `22.22%` trimmed, `287,104 bytes`, `-16.33 LUFS`).

Still open for Milestone 4:

- M4: WebAuthn passkey and production Argon2id hardening, Hetzner CX33 systemd deployment to `kural.pragnyalabs.com`, and live desktop/phone verification.

## Quick start

Prerequisites: Node.js 22+, `pnpm` 12, Python 3.12, and `uv`.

```bash
git clone https://github.com/sreenivasanac/kural-video-studio.git
cd kural-video-studio
pnpm install
```

Start the FastAPI backend in dev mode (bootstraps a local owner account at `admin@kural.local` / `kural-dev-password`):

```bash
cd backend
uv sync
KURAL_DEV_MODE=true uv run uvicorn kural_api.main:app --host 127.0.0.1 --port 8080
```

In a second terminal, start the web app (proxies `/api` and `/rss` to `127.0.0.1:8080`):

```bash
pnpm run dev:web
```

Open `http://127.0.0.1:5173/login`, sign in with `admin@kural.local` / `kural-dev-password`, and click **Load synthetic demo discourses** to populate the local SQLite database.

### Load the Chrome or Comet side panel extension

```bash
pnpm run build:ext
```

1. Open `chrome://extensions` (or Comet extensions) and enable Developer Mode.
2. Select **Load unpacked** and choose `apps/extension/dist`.
3. Create a scoped Personal Access Token under Studio **Settings** and paste it into the extension settings drawer.
4. For direct local Ollama calls from the extension, allow extension origins and restart Ollama:

```bash
launchctl setenv OLLAMA_ORIGINS "chrome-extension://*,https://kural.pragnyalabs.com,http://localhost:*"
```

### Run checks

```bash
pnpm run typecheck
pnpm run build
pnpm run test:web
pnpm run test:ext
pnpm run test:backend
cd backend && uv run ruff check . && uv run python -m kural_api.export_openapi
```

## Repo layout

```text
apps/
  web/                React 19 + Vite + Tailwind v4 PWA (/, /login, /app, /states)
  extension/          Slim Chrome / Comet MV3 side panel (Read + $0 live Pace)
packages/
  shared-types/       Zod schemas, typed API client, and synthetic sample data
  ui/                 Shared Direction A design tokens and React UI components
backend/
  kural_core/         Contracts, SQLAlchemy/SQLite WAL models, FTS5, ASR, ToS-safe LLM, budget
  kural_pacing/       Breath-safe EDL, monotonic time maps, Silero VAD, and FFmpeg/VideoToolbox renderer
  kural_voice/        Isolated Voice and GPU lip-sync package (imports only kural_core.contracts)
  kural_api/          FastAPI control plane, render/queue workers, daemon WS hub, SSE, HTTP 206 RSS, OpenAPI exporter
  kural_daemon/       Local Mac M4 Pro daemon CLI, pairing, local health server, WS worker, and launchd plist
  alembic/            Database schema migrations (0001_initial_schema, 0002_daemon_pair_tokens)
  scripts/            Live Sarvam Indic spike script
  tests/              Pytest suite (74 tests)
native/
  kural-apple-bridge/ macOS 26 Swift FoundationModels loopback companion bridge (127.0.0.1:8743)
docs/
  DESIGN_PLAN.md      Full engineering specification
  design/             Promoted Direction A prototype, states frames, and archived B/C options
  research/           Kosha, GitHub, Indic ASR, and product architecture notes
  screenshots/        Captures from the running M1 app and extension
DESIGN.md             Extracted visual design system tokens and rules
PRODUCT.md            Users, jobs, constraints, and product scope
```

## Deployment

Production deployment (Milestone 4) uses a hybrid layout:

- Control plane on a CPU-only Hetzner CX33 server behind Cloudflare (`kural.pragnyalabs.com`), running `kural_api` under systemd with `MemoryMax=1536M` and listening on `127.0.0.1:8080`.
- Heavy `h264_videotoolbox` MP4 pacing renders and optional local ASR/LLM work run on a paired Apple Silicon MacBook M4 Pro daemon over Tailscale. When the Mac is asleep, 1080p MP4 jobs wait as `waiting_daemon` while audio-only Car M4A fallback can run with single concurrency on Hetzner CPU.
- Optional serverless GPU lip-sync (`MuseTalk 1.5`) runs on Modal or RunPod only after explicit user preview and cost confirmation.

Copy `.env.example` to `.env` (kept out of git, `chmod 600` on servers) and populate only the provider keys you enable.

## Sources, credits, and license

Open-source projects and references that inform Kural Video Studio:

- `WyattBlue/auto-editor` (Unlicense), `snakers4/silero-vad` (MIT), `waywardgeek/sonic` (Apache-2.0), and `Signalsmith-Audio/signalsmith-stretch` (MIT) for silence detection and pitch-preserving time stretching.
- `AI4Bharat/IndicConformerASR` (MIT), `udgamlabs/shruti` (Apache-2.0), and Sarvam AI `saaras:v4` API docs for Indic and code-mixed speech-to-text.
- `TMElyralab/MuseTalk` (MIT) for opt-in lip-sync planning.
- `steipete/summarize` (MIT) and `vantezzen/skip-silence` (MIT) as extension reference designs.
- Licensed under the [MIT License](LICENSE).

## What data it stores or sends

- Local SQLite database (WAL mode with FTS5) stores video metadata, transcripts, summaries, channel presets, keyterm packs, prompt templates, device module preferences, job records, hashed session/PAT/RSS tokens, and integer microdollar cost ledger entries.
- API keys live exclusively in server or local `.env` files and are never exposed to the browser bundle or committed to git.
- No external API request is made for sample demo playback or `$0` browser pacing. Transcripts, audio, or prompts leave your machine only when you configure and invoke an external provider (such as Sarvam, Gemini, OpenAI, Anthropic, OpenRouter, Supadata, ElevenLabs, Krisp, Fish Audio, Modal, or HeyGen).
- Voice and GPU lip-sync jobs never send full-length media until you listen to a 30-second preview and submit an explicit signed confirmation token inside your cost cap.
