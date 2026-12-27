# Kural Video Studio

Kural Video Studio turns long-form YouTube and X videos into code-mixed transcripts, structured summaries, natural breath-preserving Car M4A and MP4 pacing, and opt-in voice conversion. It is built for listeners who follow multilingual Indian discourses (English, Hinglish, Tanglish, Tamil, Hindi, and Sanskrit) and want control over models, pacing, privacy, and spend.

- Web app: `https://kural.pragnyalabs.com`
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

Milestones 1 through 4 are complete and live at `https://kural.pragnyalabs.com` (Hetzner CX33, `127.0.0.1:8080`, systemd `kural-video-studio.service`, `MemoryMax=1536M`).

Verified live on `https://kural.pragnyalabs.com` (2026-12-26, `$0.00` live API spend):

- HTTPS and headers: `GET /` returned HTTP `200` (`ttfb=0.897s`), `Cache-Control: no-cache, no-transform`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and CSP. `/docs` falls back to the SPA without exposing Swagger UI.
- Health and memory: `/api/health` returned `status="ok"`, `dev_mode=false`, `database="ok"`, `ffmpeg` available, and `yt-dlp` available (`~/.local/bin/yt-dlp`); systemd RSS sat at `117.7 MiB` out of `1536 MiB`.
- Live Playwright and Umami: desktop (`1440x900`, `/` loaded in `3287ms`) and phone (`390x844`, `/` loaded in `1608ms`) checks passed interactive demo switching, real `/login` sign-in, all 6 Studio routes (`/app?mode=read|pace|voice|car|queue|settings`), and logout with `0` console/page/HTTP errors and `0` horizontal overflows. First-party Umami `/u/p.js` returned HTTP `200`, `/u/e` succeeded (`2xx`), and Postgres recorded the test visit.

Verified in Milestone 4 (building on Milestones 1 through 3):

- Backend tests and contract: `uv run pytest -v` passed 82/82 tests, adding coverage for production secret-key and user startup guards, `kural-hash-password --stdin`, Alembic `0001 -> 0003` upgrade/downgrade/re-upgrade, WebAuthn passkey register/list/login/delete with replay, expiry, duplicate (`409`), cross-user challenge rejection, zero-counter (`0 -> 0`) and monotonic concurrent `sign_count` guards, PAT scope enforcement (`read`, `ingest`, `pace`, `voice`, `admin`, with self-revocation allowed and `car_m4a` queue checks), and production SPA serving with `Cache-Control: no-cache, no-transform`, CSP, security headers, and env-gated Umami `/u/p.js` injection. `uv run ruff check .` reported 0 errors; `openapi.json` exports OpenAPI 3.1.0 with 66 paths.
- macOS 26 Swift bridge (`native/kural-apple-bridge/`): `swift test` passed 4/4 Swift Testing tests covering constant-time bearer auth, HTTP request parsing, loopback routing, and `FoundationModelsResponder` availability probing.
- TypeScript and builds: unified `pnpm run typecheck` and `pnpm run build` passed across `packages/shared-types`, `packages/ui`, `apps/web`, and `apps/extension`.
- Frontend unit tests: `pnpm run test:web` passed 10/10 Vitest tests (including WebAuthn unavailable notice on `/login` and outline Passkeys enrollment controls in Settings); `pnpm run test:ext` passed 18/18 Vitest tests.
- Unified production Playwright E2E and MV3 extension smoke: Playwright against `kural_api` serving `apps/web/dist` (`127.0.0.1:18080`, temporary SQLite DB, `$0` API spend) checked all 9 routes across `1440x900`, `768x1024`, and `390x844` (27 route-by-viewport checks) with security headers, `no-transform`, and Umami script injection verified, `0` app/page/HTTP errors, and `0` horizontal overflows (only the nginx-only `/u/p.js` script returned 404 locally without the reverse proxy). An unpacked Chrome MV3 extension smoke test loaded `apps/extension/dist` in headless Chromium at `380x760`, switched Read -> Pace -> Settings drawer, and passed with `0` console/page errors and `0` horizontal overflow (`380 / 380`). `impeccable detect --json --changed` reported `0` primary findings (4 pre-existing advisory notes).

Earlier verified milestones:

- Live Sarvam `saaras:v4` spike ([results](docs/research/sarvam-spike-results.md)): 3 real YouTube clips (`R3No-fFeiKs` 25 s Tanglish REST in 2.60 s with 46/46 timed words, `G320aawWnH4` 45 s Tamil Upanyasam 5-step Batch on AWS in 8.64 s with 83/83 timed words, and `kRVveygyTfw` 45 s English and Sanskrit 5-step Batch on AWS in 8.64 s with 111/111 timed words). Total estimated cost: `$0.009905`, with `0` null word timestamps across `240` words.
- M4 Pro pacing render smoke (`G320aawWnH4` 45 s excerpt, `base_speed=1.25`, `pause_floor_ms=250`, `silence_speed=3.0`): `h264_videotoolbox` detected, `pysilero_vad` ran in `0.13 s` (`11` speech intervals), Car M4A rendered in `1.049 s` (`45,000 ms` to `35,000 ms`, `22.22%` trimmed, `287,104 bytes`, `-16.33 LUFS`).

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

Open `http://localhost:5173/login`, sign in with `admin@kural.local` / `kural-dev-password`, and click **Load synthetic demo discourses** to populate the local SQLite database. Using `localhost` (instead of `127.0.0.1`) also allows local WebAuthn passkey enrollment.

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
  alembic/            Database schema migrations (0001_initial_schema, 0002_daemon_pair_tokens, 0003_webauthn_credentials)
  scripts/            Live Sarvam Indic spike script
  tests/              Pytest suite (82 tests)
deploy/               Hetzner CX33 systemd unit, nginx reference config, and deploy.sh
Dockerfile            Multi-stage container image (web SPA + FastAPI backend)
docker-compose.yml    Single-container self-host config bound to 127.0.0.1:8080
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

Generate an Argon2id password hash without placing the plaintext password on your command line:

```bash
(cd backend && uv run kural-hash-password)
```

For production (`KURAL_DEV_MODE=false`), set a non-default `KURAL_SECRET_KEY` of at least 32 characters and `KURAL_ADMIN_PASSWORD_HASH` before startup. Configure `KURAL_RP_ID`, `KURAL_RP_ORIGINS`, and `KURAL_CORS_ORIGINS` for your domain to enable WebAuthn passkeys.

Self-host with Docker Compose:

```bash
cp .env.example .env
# Fill KURAL_SECRET_KEY, KURAL_ADMIN_EMAIL, KURAL_ADMIN_PASSWORD_HASH (wrapped in single quotes: '$argon2id$...' so Compose keeps '$' signs), and provider keys
docker compose up -d --build
curl -fsS http://127.0.0.1:8080/api/health
```

For Hetzner CX33 systemd deployment, `deploy/kural-video-studio.service`, `deploy/nginx-kural.pragnyalabs.com.conf`, and `deploy/deploy.sh` build the SPA locally, sync backend and static assets without touching `.env`, run Alembic migrations, and restart the service behind nginx.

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
