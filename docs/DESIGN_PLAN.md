# Kural Video Studio — Engineering Design Plan

**Product:** Kural Video Studio (`kural-video-studio`, MIT open-source)
**Domain:** `kural.pragnyalabs.com` (public landing page at `/`, login-gated Studio at `/app`)
**Status:** Architecture & Implementation Plan (v1) · Date: 2026-12-26
**Source of Truth:** [PRODUCT.md](../PRODUCT.md), [research-and-options.md](research/research-and-options.md), [product-architecture-evaluation.md](research/product-architecture-evaluation.md)

---

## 1. Monorepo Architecture & Package Boundaries

Kural Video Studio uses a **single monorepo, single subdomain, single shared media/transcript pipeline**, split cleanly across a `pnpm` TypeScript frontend workspace and a `uv` Python 3.12 backend workspace.

### 1.1 Directory Layout

```text
kural-video-studio/
├── pnpm-workspace.yaml              # Includes apps/*, packages/*, plus pnpm 11 allowBuilds
├── package.json                     # Root workspace scripts (dev, build, lint, typecheck, test)
├── docker-compose.yml               # One-command self-host stack for MIT open-source users
├── apps/
│   ├── web/                         # React 19 + Vite + Tailwind v4 + shadcn/ui (Base UI) + Motion PWA
│   │   ├── src/
│   │   │   ├── routes/
│   │   │   │   ├── landing/         # Public '/' landing page + static interactive demo (no API spend)
│   │   │   │   └── app/             # Login-gated '/app' (Read / Pace / Voice / Queue / Settings)
│   │   │   ├── workers/             # Silero VAD ONNX Web Worker & AudioWorklet processor
│   │   │   └── pwa/                 # Service worker, manifest, Web Share Target (YT/X mobile share)
│   │   └── vite.config.ts
│   └── extension/                   # Slim Chrome / Comet MV3 Extension (Read + $0 Live Pace only)
│       ├── manifest.json            # side_panel, activeTab, storage, scripting; minimal host perms
│       └── src/
│           ├── background/          # Service worker: auth token, local daemon / cloud routing
│           ├── content/             # YouTube/X caption capture + live WebAudio/VAD pacing bridge
│           ├── sidepanel/           # Slim Read + Live Pace UI + "Open in Studio ↗" handoff
│           └── offscreen/           # Optional offscreen ONNX runtime fallback if page CSP blocks WASM
├── packages/
│   ├── ui/                          # Shared Base UI / shadcn components, transcript & pacing widgets
│   └── shared-types/                # Canonical TS types + Zod schemas (generated from OpenAPI)
├── backend/
│   ├── pyproject.toml               # uv workspace root (Python 3.12+)
│   ├── alembic/                     # Schema migrations (SQLite WAL default, Postgres compatible)
│   ├── kural_core/                  # Ingestion, ASR router, ToS-safe LLM router, DB, config, queue, RSS
│   ├── kural_pacing/                # Silero VAD, auto-editor/FFmpeg EDL, sonic/signalsmith, MP4/M4A
│   ├── kural_voice/                 # Decoupled Accent & GPU Lip-Sync studio (zero-rewrite splittable)
│   ├── kural_daemon/                # Local Mac M4 Pro runner (Tailscale/localhost, yt-dlp, local AI, renders)
│   └── kural_api/                   # FastAPI control plane, auth, SSE/polling, Compute Router, static SPA
├── native/
│   └── kural-apple-bridge/          # Optional Swift package (macOS 26 Foundation Models / MLX local HTTP)
├── fixtures/                        # Real Hinglish/Tanglish/Sanskrit/English test audio & expected outputs
└── docs/
    ├── DESIGN_PLAN.md               # This document
    └── DESIGN.md                    # Visual tokens, typography & motion grammar (locked after prototypes)
```

### 1.2 Strict Package Boundary Graph (Zero-Rewrite `kural_voice` Split)

```mermaid
flowchart LR
    WEB["apps/web (PWA)"] --> TYPES["packages/shared-types"]
    WEB --> UI["packages/ui"]
    EXT["apps/extension (MV3)"] --> TYPES
    EXT --> UI

    WEB --> API["backend/kural_api"]
    EXT --> API
    EXT -. "localhost:8742" .-> DAEMON["backend/kural_daemon (M4 Pro)"]
    API <-->|"Tailscale / Outbound WS"| DAEMON

    API --> CORE["backend/kural_core"]
    API --> PACING["backend/kural_pacing"]
    API --> VOICE["backend/kural_voice"]

    DAEMON --> CORE
    DAEMON --> PACING
    DAEMON -. "127.0.0.1 HTTP" .-> SWIFT["native/kural-apple-bridge"]

    PACING --> CONTRACTS["kural_core.contracts"]
    VOICE --> CONTRACTS
    CORE --> CONTRACTS
```

**Isolation Invariants (enforced by CI import-linter):**
1. **`kural_voice` imports ONLY `kural_core.contracts`** (`MediaRef`, `TranscriptContract`, `CostEstimate`, `CostLedgerPort`, `StoragePort`, `JobStatusPort`). It **never** imports SQLAlchemy models, `kural_pacing`, or `kural_api` internals.
2. `kural_voice` exposes its own `APIRouter` (`create_voice_router(deps: VoiceServiceDeps)`) plus standalone FastAPI factory (`create_standalone_app()`). Today it mounts inside `kural_api` at `/api/voice/*`; if Voice ever splits to `voice.pragnyalabs.com`, only the dependency adapter swaps from in-process SQLite repo to HTTP/Postgres client — **zero rewrite**.
3. **Contract single source of truth:** Backend Pydantic v2 schemas export `openapi.json`; `pnpm --filter @kural/shared-types codegen` regenerates TS types and Zod validators so `apps/web`, `apps/extension`, and `backend/*` never drift.
4. **Extension slimness rule:** `apps/extension` imports **only** `Read` and `Live Pace` UI components from `packages/ui`. Heavy render queues, Voice sliders, and GPU lip-sync controls live exclusively in `apps/web` behind `"Open in Studio ↗"`.

---

## 2. Data Schema (SQLite WAL with Clean Postgres Upgrade Path)

### 2.1 Storage & Portability Conventions

- **Default Engine:** SQLite 3 with `aiosqlite` + SQLAlchemy 2.0 async + Alembic migrations.
- **Required SQLite Pragmas (set on every connection):**
  ```sql
  PRAGMA journal_mode = WAL;
  PRAGMA synchronous = NORMAL;
  PRAGMA foreign_keys = ON;
  PRAGMA busy_timeout = 5000;
  PRAGMA temp_store = MEMORY;
  ```
- **Postgres Upgrade Rules:**
  - All primary keys are **ULID/UUIDv7 strings** (`CHAR(26)` / `VARCHAR(36)`), generated in application code — no SQLite `AUTOINCREMENT` assumptions.
  - All monetary values stored as **64-bit integer microdollars** (`1 USD = 1_000_000 micros`) to avoid floating-point drift.
  - All timestamps stored as **UTC ISO-8601** (`DateTime(timezone=True)` in SQLAlchemy).
  - Structured columns use SQLAlchemy `JSON().with_variant(JSONB(), "postgresql")`.
  - Full-text search uses SQLite FTS5 (`transcript_segments_fts` via triggers) abstracted behind a `TranscriptSearchRepo` interface so Postgres switches cleanly to `tsvector` + GIN index.

### 2.2 Core Tables (12 Domain Tables + Supporting System Tables)

#### 1. `videos`
Canonical record for every ingested YouTube or X video ("Ingest once, reuse everywhere").

| Column | Type / Constraints | Purpose |
|---|---|---|
| `id` | `TEXT PK` (ULID) | Internal video ID |
| `source_platform` | `TEXT NOT NULL CHECK (IN ('youtube','x','upload'))` | Origin platform |
| `source_id` | `TEXT NOT NULL` | YouTube `videoId` or X `tweetId` |
| `source_url` | `TEXT NOT NULL` | Canonical watch URL |
| `title` | `TEXT NOT NULL` | Video title / tweet excerpt |
| `channel_id` | `TEXT` | YouTube channel ID or X handle |
| `channel_name` | `TEXT` | Display creator name |
| `duration_sec` | `INTEGER` | Media duration in seconds |
| `thumbnail_url` | `TEXT` | Cached thumbnail path or URL |
| `detected_langs_json` | `JSON` | e.g. `[{"lang":"ta-IN","ratio":0.45},{"lang":"en-IN","ratio":0.55}]` |
| `media_cache_json` | `JSON` | Local/server paths, codecs, byte sizes, SHA-256, `cache_host` (`daemon`/`server`) |
| `matched_preset_id` | `TEXT FK -> channel_presets(id) ON DELETE SET NULL` | Auto-matched preset |
| `overrides_json` | `JSON NOT NULL DEFAULT '{}'` | Layer 2 per-video settings overrides |
| `status` | `TEXT NOT NULL` | `pending`, `ingesting`, `ready`, `error` |
| `created_at` / `updated_at` | `TIMESTAMP NOT NULL` | Audit timestamps |

- **Indexes:** `UNIQUE(source_platform, source_id)`, `INDEX(channel_id)`, `INDEX(created_at DESC)`.

#### 2. `transcripts`
Versioned transcripts per video (a video can have free `captions` AND a higher-accuracy `sarvam:saaras:v4` `codemix` transcript).

| Column | Type / Constraints | Purpose |
|---|---|---|
| `id` | `TEXT PK` | Transcript ID |
| `video_id` | `TEXT NOT NULL FK -> videos(id) ON DELETE CASCADE` | Parent video |
| `provider` | `TEXT NOT NULL` | `captions`, `sarvam:saaras:v4`, `gemini-3.5-flash`, `indicconformer`, `shruti`, `kapture-v3` |
| `mode` | `TEXT NOT NULL` | `codemix`, `transcribe`, `translate`, `translit`, `verbatim` |
| `language_code` | `TEXT` | Primary language or `unknown` |
| `keyterm_pack_id` | `TEXT FK -> keyterm_packs(id) ON DELETE SET NULL` | Glossary used during ASR |
| `timestamp_granularity` | `TEXT NOT NULL CHECK (IN ('word','chunk','interpolated'))` | Explicit word vs chunk contract |
| `diarized` | `BOOLEAN NOT NULL DEFAULT FALSE` | Speaker labels present |
| `is_active` | `BOOLEAN NOT NULL DEFAULT TRUE` | Active transcript shown in Read/Pace/Voice |
| `cost_usd_micros` | `BIGINT NOT NULL DEFAULT 0` | Actual ASR spend |
| `metadata_json` | `JSON` | Provider job ID, latency ms, confidence stats |
| `created_at` | `TIMESTAMP NOT NULL` | Creation timestamp |

- **Indexes:** `INDEX(video_id, is_active)`, `INDEX(provider)`.

#### 3. `transcript_segments` (+ `transcript_segments_fts`)
Timed utterances with optional multi-script representations and word-level timing payload.

| Column | Type / Constraints | Purpose |
|---|---|---|
| `id` | `TEXT PK` | Segment ID |
| `transcript_id` | `TEXT NOT NULL FK -> transcripts(id) ON DELETE CASCADE` | Parent transcript |
| `seq` | `INTEGER NOT NULL` | 0-based order |
| `start_ms` | `INTEGER NOT NULL` | Segment start (ms) |
| `end_ms` | `INTEGER NOT NULL CHECK (end_ms >= start_ms)` | Segment end (ms) |
| `speaker` | `TEXT` | Speaker label (`S1`, `Dushyanth Sridhar`, etc.) |
| `text_codemix` | `TEXT NOT NULL` | Canonical code-mixed text |
| `text_native` | `TEXT` | Pure native script (Devanagari/Tamil) if generated |
| `text_translit` | `TEXT` | Latin transliteration if generated |
| `text_english` | `TEXT` | English translation if generated |
| `words_json` | `JSON` | `[{"w":"Advaita","s":1240,"e":1780,"c":0.97}]` (nullable if `chunk`) |
| `avg_confidence` | `REAL` | Mean ASR confidence `0.0..1.0` |

- **Indexes:** `UNIQUE(transcript_id, seq)`, `INDEX(transcript_id, start_ms)`.
- **FTS5 Virtual Table:** `transcript_segments_fts(text_codemix, text_native, text_translit, text_english, content='transcript_segments')`.

#### 4. `summaries`
Structured AI insights, chapters, and Q&A artifacts bound to a specific transcript and prompt template.

| Column | Type / Constraints | Purpose |
|---|---|---|
| `id` | `TEXT PK` | Summary ID |
| `video_id` | `TEXT NOT NULL FK -> videos(id) ON DELETE CASCADE` | Parent video |
| `transcript_id` | `TEXT NOT NULL FK -> transcripts(id) ON DELETE CASCADE` | Source transcript |
| `prompt_template_id` | `TEXT FK -> prompt_templates(id) ON DELETE SET NULL` | Template used |
| `llm_provider` | `TEXT NOT NULL` | `openai_byok`, `openai_siwc`, `anthropic_byok`, `claude_cli`, `gemini`, `ollama`, `lmstudio`, `apple_fm` |
| `llm_model` | `TEXT NOT NULL` | Exact model identifier |
| `content_md` | `TEXT NOT NULL` | Rendered Markdown summary |
| `structured_json` | `JSON` | Parsed chapters (`[{title, start_ms, end_ms, takeaways}]`), quotes, glossary terms |
| `input_tokens` / `output_tokens` | `INTEGER` | Token accounting |
| `cost_usd_micros` | `BIGINT NOT NULL DEFAULT 0` | Actual LLM spend |
| `latency_ms` | `INTEGER` | End-to-end generation time |
| `created_at` | `TIMESTAMP NOT NULL` | Creation timestamp |

- **Indexes:** `INDEX(video_id, created_at DESC)`, `INDEX(transcript_id)`.

#### 5. `channel_presets`
Auto-applied Layer 1/3 recipes per creator/channel or topic pattern.

| Column | Type / Constraints | Purpose |
|---|---|---|
| `id` | `TEXT PK` | Preset ID |
| `name` | `TEXT NOT NULL UNIQUE` | e.g., `Vedanta / Swami Sarvapriyananda`, `Tamil / Dushyanth Sridhar` |
| `match_rules_json` | `JSON NOT NULL` | `{"channel_ids":[...],"channel_handles":[...],"title_regex":null}` |
| `asr_provider_chain_json` | `JSON NOT NULL` | Ordered ASR fallback list + mode (`codemix`) |
| `keyterm_pack_id` | `TEXT FK -> keyterm_packs(id) ON DELETE SET NULL` | Default glossary pack |
| `prompt_template_id` | `TEXT FK -> prompt_templates(id) ON DELETE SET NULL` | Default summary template |
| `pacing_preset_json` | `JSON NOT NULL` | Default pause floor, breath pad, target speed, adaptive curve |
| `auto_car_export` | `BOOLEAN NOT NULL DEFAULT FALSE` | Auto-build Car M4A + add to RSS |
| `priority` | `INTEGER NOT NULL DEFAULT 100` | Tie-breaker when multiple rules match |
| `is_builtin` | `BOOLEAN NOT NULL DEFAULT FALSE` | Seeded preset vs user-defined |
| `updated_at` | `TIMESTAMP NOT NULL` | Last modified |

- **Indexes:** `INDEX(priority ASC)`.

#### 6. `keyterm_packs`
Reusable domain glossaries (up to 50 terms per Sarvam `saaras:v4` request, also injected into LLM cleanup/summary prompts).

| Column | Type / Constraints | Purpose |
|---|---|---|
| `id` | `TEXT PK` | Pack ID |
| `name` | `TEXT NOT NULL UNIQUE` | e.g., `Advaita Vedanta`, `Vaishnava / Tamil Pasurams`, `AI Systems` |
| `language_tags_json` | `JSON NOT NULL` | e.g. `["sa-IN","ta-IN","en-IN"]` |
| `terms_json` | `JSON NOT NULL` | Ordered array of `{term, script_hint, aliases[]}` (top 50 sent to Sarvam) |
| `description` | `TEXT` | User notes |
| `updated_at` | `TIMESTAMP NOT NULL` | Last modified |

#### 7. `prompt_templates`
Customizable structured summary & Q&A templates.

| Column | Type / Constraints | Purpose |
|---|---|---|
| `id` | `TEXT PK` | Template ID |
| `name` | `TEXT NOT NULL UNIQUE` | e.g., `Discourse Study Notes`, `Executive Brief`, `Quote & Verse Extractor` |
| `kind` | `TEXT NOT NULL CHECK (IN ('summary','chapters','qa','cleanup'))` | Prompt role |
| `system_prompt` | `TEXT NOT NULL` | System instructions |
| `user_prompt_template` | `TEXT NOT NULL` | Jinja2/Mustache vars: `{{transcript}}`, `{{keyterms}}`, `{{title}}`, `{{duration}}` |
| `output_schema_json` | `JSON` | Optional JSON schema for structured UI sections |
| `preferred_llm_json` | `JSON` | Optional provider/model override |
| `is_default` | `BOOLEAN NOT NULL DEFAULT FALSE` | Default template for its `kind` |
| `updated_at` | `TIMESTAMP NOT NULL` | Last modified |

#### 8. `render_jobs`
Async jobs for Pace Tier B/C exports (Pause-Cut MP4, Car M4A, Private RSS items).

| Column | Type / Constraints | Purpose |
|---|---|---|
| `id` | `TEXT PK` | Job ID |
| `video_id` | `TEXT NOT NULL FK -> videos(id) ON DELETE CASCADE` | Target video |
| `transcript_id` | `TEXT FK -> transcripts(id) ON DELETE SET NULL` | Timestamps used for guardrails/curve |
| `job_type` | `TEXT NOT NULL CHECK (IN ('pace_mp4','car_m4a','rss_publish'))` | Render target |
| `compute_target` | `TEXT NOT NULL CHECK (IN ('local_daemon','hetzner_cpu'))` | Where job executed |
| `params_json` | `JSON NOT NULL` | Snapshot of pacing parameters + chapter range |
| `status` | `TEXT NOT NULL` | `queued`, `waiting_daemon`, `running`, `completed`, `failed`, `cancelled` |
| `progress_pct` | `INTEGER NOT NULL DEFAULT 0` | `0..100` |
| `output_path` | `TEXT` | Relative asset path in media store |
| `output_duration_sec` | `INTEGER` | Compressed duration after pause/tempo pacing |
| `output_bytes` | `BIGINT` | File size |
| `time_map_json` | `JSON` | Piecewise `(orig_ms -> paced_ms)` remap for synced transcript seek |
| `in_rss_feed` | `BOOLEAN NOT NULL DEFAULT FALSE` | Exposed in private podcast RSS |
| `error_message` | `TEXT` | Failure detail |
| `created_at` / `completed_at` | `TIMESTAMP` | Lifecycle timestamps |

- **Indexes:** `INDEX(video_id, created_at DESC)`, `INDEX(status)`, `INDEX(in_rss_feed, completed_at DESC)`.

#### 9. `voice_jobs`
Accent conversion & opt-in GPU lip-sync jobs with **mandatory server-enforced preview & cost confirmation**.

| Column | Type / Constraints | Purpose |
|---|---|---|
| `id` | `TEXT PK` | Voice job ID |
| `video_id` | `TEXT NOT NULL FK -> videos(id) ON DELETE CASCADE` | Target video |
| `transcript_id` | `TEXT FK -> transcripts(id) ON DELETE SET NULL` | Reference transcript |
| `audio_provider` | `TEXT NOT NULL` | `elevenlabs_vc_v2`, `krisp_ac`, `sarvam_dub`, `fish_s2_pro` |
| `lipsync_provider` | `TEXT` | `NULL` (audio-only), `musetalk_1_5`, `heygen` |
| `range_start_ms` / `range_end_ms` | `INTEGER NOT NULL` | Full video or selected chapter subset |
| `params_json` | `JSON NOT NULL` | Accent/Melody/Cadence sliders, target accent, GPU options |
| `status` | `TEXT NOT NULL` | `preview_running`, `awaiting_confirmation`, `confirmed_queued`, `running`, `completed`, `failed`, `cancelled` |
| `preview_start_ms` / `preview_duration_sec` | `INTEGER NOT NULL DEFAULT 30` | Mandatory 30 s preview window |
| `preview_asset_path` | `TEXT` | Generated 30 s sample audio/video |
| `estimated_cost_micros` | `BIGINT NOT NULL` | Upper-bound full-run estimate locked at preview |
| `confirmation_token_hash` | `TEXT` | SHA-256 of one-time confirmation token |
| `confirmation_expires_at` | `TIMESTAMP` | 15-minute expiry |
| `confirmed_at` | `TIMESTAMP` | Non-null required before full execution |
| `actual_cost_micros` | `BIGINT NOT NULL DEFAULT 0` | Reconciled spend |
| `output_asset_path` | `TEXT` | Final audio/video output |
| `error_message` | `TEXT` | Failure detail |
| `created_at` / `completed_at` | `TIMESTAMP` | Lifecycle timestamps |

- **Indexes:** `INDEX(video_id, created_at DESC)`, `INDEX(status)`.
- **Constraint:** `CHECK (status NOT IN ('confirmed_queued','running','completed') OR (preview_asset_path IS NOT NULL AND confirmed_at IS NOT NULL))`.

#### 10. `cost_ledger`
Append-only spend ledger powering the `<$15/mo` budget alerts, daily caps, and cost reports.

| Column | Type / Constraints | Purpose |
|---|---|---|
| `id` | `TEXT PK` | Ledger entry ID |
| `video_id` | `TEXT FK -> videos(id) ON DELETE SET NULL` | Associated video |
| `batch_queue_id` | `TEXT FK -> batch_queues(id) ON DELETE SET NULL` | Associated batch if any |
| `category` | `TEXT NOT NULL CHECK (IN ('ingest','asr','llm','voice_audio','voice_lipsync','gpu'))` | Spend category |
| `provider` | `TEXT NOT NULL` | e.g., `sarvam:saaras:v4`, `supadata`, `gemini`, `elevenlabs_vc_v2`, `modal_musetalk` |
| `units_consumed` | `REAL NOT NULL` | Minutes, tokens, credits, or GPU seconds |
| `unit_type` | `TEXT NOT NULL` | `audio_sec`, `tokens`, `credits`, `gpu_sec` |
| `estimated_cost_micros` | `BIGINT NOT NULL` | Pre-run estimate |
| `actual_cost_micros` | `BIGINT NOT NULL` | Post-run billed cost |
| `is_preview` | `BOOLEAN NOT NULL DEFAULT FALSE` | Distinguishes 30 s sample preview cost |
| `created_at` | `TIMESTAMP NOT NULL` | Ledger timestamp |

- **Indexes:** `INDEX(created_at DESC)`, `INDEX(category, created_at)`, `INDEX(video_id)`, `INDEX(batch_queue_id)`.

#### 11. `batch_queues` (+ `batch_queue_items`)
Playlist, channel, and multi-URL batch processor with pause/resume, backoff, and hard budget caps.

| Table & Column | Type / Constraints | Purpose |
|---|---|---|
| **`batch_queues.id`** | `TEXT PK` | Queue ID |
| `name` | `TEXT NOT NULL` | Playlist/channel title or user label |
| `source_type` | `TEXT NOT NULL CHECK (IN ('playlist','channel','url_list'))` | Source kind |
| `source_url` | `TEXT` | Playlist or channel URL |
| `preset_id` | `TEXT FK -> channel_presets(id) ON DELETE SET NULL` | Applied preset |
| `pipeline_stages_json` | `JSON NOT NULL` | e.g. `["ingest","asr","summary","car_m4a"]` |
| `status` | `TEXT NOT NULL` | `queued`, `running`, `paused`, `completed`, `partial_failed`, `cancelled` |
| `concurrency` | `INTEGER NOT NULL DEFAULT 1` | Max parallel items |
| `max_item_cost_micros` | `BIGINT NOT NULL` | Per-item hard cap |
| `max_total_cost_micros` | `BIGINT NOT NULL` | Queue-wide hard cap |
| `spent_cost_micros` | `BIGINT NOT NULL DEFAULT 0` | Running queue spend |
| `created_at` / `updated_at` | `TIMESTAMP NOT NULL` | Lifecycle timestamps |
| **`batch_queue_items.id`** | `TEXT PK` | Item ID |
| `queue_id` | `TEXT NOT NULL FK -> batch_queues(id) ON DELETE CASCADE` | Parent queue |
| `video_id` | `TEXT FK -> videos(id) ON DELETE SET NULL` | Resolved video once ingested |
| `source_url` | `TEXT NOT NULL` | Item URL |
| `position` | `INTEGER NOT NULL` | Queue order |
| `status` | `TEXT NOT NULL` | `pending`, `running`, `done`, `failed`, `skipped_budget`, `cancelled` |
| `attempt_count` | `INTEGER NOT NULL DEFAULT 0` | Retry counter (max 3) |
| `next_retry_at` | `TIMESTAMP` | Backoff wake time |
| `estimated_cost_micros` | `BIGINT NOT NULL DEFAULT 0` | Pre-stage estimate |
| `actual_cost_micros` | `BIGINT NOT NULL DEFAULT 0` | Reconciled item spend |
| `last_error` | `TEXT` | Error summary |

- **Indexes:** `INDEX(batch_queues.status)`, `UNIQUE(batch_queue_items.queue_id, position)`, `INDEX(batch_queue_items.status, next_retry_at)`.

#### 12. `device_module_prefs`
Per-device UI module visibility and defaults (e.g., hide Voice/Lip-Sync on desktop extension; prioritize Car Audio on mobile PWA).

| Column | Type / Constraints | Purpose |
|---|---|---|
| `id` | `TEXT PK` | Record ID |
| `device_profile` | `TEXT NOT NULL UNIQUE CHECK (IN ('extension_desktop','web_desktop','pwa_mobile'))` | Device class |
| `enabled_modules_json` | `JSON NOT NULL` | `{"read":true,"live_pace":true,"render_pace":true,"car_audio":true,"voice_accent":false,"voice_lipsync":false,"batch_queue":true}` |
| `default_tab` | `TEXT NOT NULL DEFAULT 'read'` | Initial workspace tab |
| `compact_density` | `BOOLEAN NOT NULL DEFAULT FALSE` | Layout density toggle |
| `updated_at` | `TIMESTAMP NOT NULL` | Last updated |

**Supporting System Tables (minimal, omitted from domain count):** `users` (single owner or multi-user self-host, Argon2id hash, RSS secret token hash), `sessions` (opaque session ID hash, expiry, device label), `paired_daemons` (Tailscale hostname, public key / HMAC secret hash, last heartbeat, capabilities JSON), `global_settings` (singleton JSON blob for Layer 3 defaults).

---

## 3. Ingestion & Batch Queue Pipeline

### 3.1 Three-Tier Ingestion Waterfall (Defeating YouTube Cloud IP Blocks)

Because YouTube aggressively blocks datacenter IPs (`youtube-transcript-api` and `yt-dlp` on Hetzner fail with HTTP 429 / bot checks), ingestion always prefers **browser-origin** and **residential Mac** paths before touching a paid cloud API:

```mermaid
flowchart TD
    URL["User submits YouTube / X URL"] --> CACHE{"Cached in videos?"}
    CACHE -->|Yes| REUSE["Reuse cached media & transcript ($0)"]
    CACHE -->|No| T1{"Tier 1: From Chrome/Comet Extension?"}
    T1 -->|Yes| CAP["Extract YT ytInitialPlayerResponse json3<br/>or X HLS/WebVTT directly in tab ($0)"]
    CAP -->|Clean captions & no audio needed| DONE1["Store transcript (captions)"]
    CAP -->|Need audio for Indic ASR/Pace/Voice| T2
    T1 -->|No (Mobile PWA / URL paste)| T2{"Tier 2: Local M4 Pro Daemon online?"}
    T2 -->|Yes| YTDLP["Local M4 Pro yt-dlp (residential IP, $0)<br/>Extract metadata + subs + M4A/MP4"]
    YTDLP --> DONE2["Cache on M4 Pro + sync metadata/transcript"]
    T2 -->|No (Mac asleep / Cloud Only)| T3{"Tier 3: Budget allows Supadata fallback?"}
    T3 -->|Yes| SUPA["Supadata API (YT & X)<br/>1 cr native caption / 2 cr/min AI"]
    T3 -->|No| WAIT["Queue as waiting_daemon until Mac wakes"]
```

**Platform-Specific Details:**
- **YouTube (Extension Tier 1):** Content script reads `ytInitialPlayerResponse.captions.playerCaptionsTracklistRenderer.captionTracks` (prefers manual track over auto-generated; requests `&fmt=json3` to preserve per-word `tOffsetMs` timings whenever YouTube provides them). Zero extra API keys, zero IP block.
- **X / Twitter (Extension Tier 1 & Local Tier 2):** Content script captures tweet video metadata and `.vtt` caption URL if present; for uncaptioned X videos (the common case), `kural_daemon` runs `yt-dlp` locally to pull the highest bitrate MP4/M4A stream.
- **Media Normalization & Disk Quota:** Downloaded audio is cached in its native compressed form (`m4a`/`opus`) for Pace/Voice and lazily decoded to 16 kHz mono PCM WAV only when an ASR engine requires it (deleted after ASR completes). LRU cache manager enforces configurable disk limits (`20 GB` default on M4 Pro, `10 GB` on Hetzner CX33), pinning active RSS enclosures and starred videos.

### 3.2 Playlist & Channel Batch Queue Engine

- **Expansion:**
  - YouTube playlist/channel URLs resolved via `yt-dlp --flat-playlist --dump-json` (on M4 Pro daemon) or YouTube Data / RSS feed (`https://www.youtube.com/feeds/videos.xml?channel_id=...` — works reliably even from Hetzner without API keys for the latest 15 videos!).
  - Supports `max_items` (default 20), `published_after` filter, and duplicate skipping against `videos(source_platform, source_id)`.
- **Execution Loop:**
  - Async worker loop inside `kural_api` (and delegated compute steps on `kural_daemon`) claims `pending` items in `position` order while `queue.status == 'running'`.
  - **Pause / Resume:** `POST /api/queues/{id}/pause` stops claiming new items immediately (in-flight item finishes its current stage cleanly to avoid corrupt files); `resume` continues from the next pending item.
  - **Retry Backoff:** Transient errors (HTTP 429, 5xx, network timeout, Tailscale blip) retry up to 3 times with exponential backoff + jitter: `15 s → 45 s → 180 s`. Permanent errors (HTTP 404, private/deleted video, unsupported DRM) fail fast (`attempt_count = 3`).
  - **Hard Per-Item & Per-Queue Cost Guard:** Before every metered step (`supadata`, `sarvam`, paid `llm`), `BudgetGuard.check_and_reserve()` computes the upper-bound estimate from `duration_sec`. If `item_est > queue.max_item_cost_micros` or `queue.spent_cost_micros + item_est > queue.max_total_cost_micros`, the item is marked `skipped_budget` (with exact reason and dollar figure) and the queue never overspends.

---

## 4. Pluggable ASR Router (Indic Code-Mixed First)

### 4.1 Provider Matrix & Routing Policy

Every ASR engine implements `ASRProvider`:
```python
class ASRProvider(Protocol):
    id: str
    supports_keyterms: bool
    supports_diarization: bool
    max_sync_duration_sec: int
    def estimate_cost_micros(self, duration_sec: int, opts: ASROptions) -> int: ...
    async def transcribe(self, audio: MediaRef, opts: ASROptions) -> TranscriptDraft: ...
```

| Provider ID | Strength & Role | Mode / Capabilities | Cost | Where It Runs |
|---|---|---|---|---|
| `captions` | Instant $0 baseline for clean English & manually captioned talks | Native / auto YT & X captions (`json3` / `vtt`) | **$0** | Browser tab / `yt-dlp` |
| `sarvam:saaras:v4` | **Primary Indic code-mix** (Tamil/Tanglish, Hindi/Hinglish, Sanskrit `sa-IN`, Indian English) | **5 modes** (`transcribe`, `translate`, `verbatim`, `translit`, `codemix`); up to **50 `keyterms`**; REST `≤ 30 s`, Batch API `≤ 2 hr` w/ diarization | ~₹0.49/min (~$0.31/hr); ~₹0.59/min (~$0.37/hr) diarized | Cloud API |
| `gemini-3.5-flash` / `gemini-3-pro` | Multimodal ASR when **slides, whiteboards, or code** matter, or secondary multilingual fallback | Audio + sampled scene-change keyframes; native Hindi/Tamil/Sanskrit understanding | Token-based (~$0.05–$0.25/hr on Flash) | Cloud API (`GEMINI_API_KEY`) |
| `indicconformer` | Best **$0 offline** Indic model (AI4Bharat 600M, MIT, 22 languages incl. Hindi/Tamil/Sanskrit) | High Hindi/Indic accuracy; outputs English words in native script (optional local LLM codemix pass) | **$0** | Local M4 Pro Daemon |
| `shruti` | Ultra-light (~30 MB, Apache-2.0) offline/browser draft ASR (`Hinglish`, `Tamil-En`, `Sanskrit-En`) | Fast offline fallback; higher Tamil WER (~38.5% FLEURS) — clearly labeled *Offline Draft* | **$0** | Local M4 Pro / Browser ONNX |
| `kapture-v3` | Budget Indic cloud ASR plugin (FonadaLabs, 10 Indian langs + English) | Segment timestamps; behind opt-in flag pending Tanglish/Sanskrit fixture validation | ~$0.06/hr | Cloud API |

### 4.2 Routing & Optional `Kikiwake` Pre-Router

1. **Channel Preset Match:** If the video matches a `channel_preset` (e.g., Dushyanth Sridhar or Swami Sarvapriyananda), use its exact `asr_provider_chain` and inject its `keyterm_pack` (top 50 terms).
2. **Optional `Kikiwake` 1.5 s Language Router (Local M4 Pro, ~19 ms/window):** When no preset matches and `auto_language_route` is enabled, Silero VAD selects 3 speech windows (at 10%, 40%, 70% of duration, 1.5 s each) and runs `haku-kikiwake`.
   - Pure English (`en > 0.90`) + clean native captions available → **`captions` ($0)**.
   - Mixed Indic/English or Sanskrit detected → promote **`sarvam:saaras:v4` (`mode="codemix"`)** (or local `indicconformer` if compute policy is `local_only`).
3. **Long Audio Chunking (> 2 hr):** Sarvam Batch API accepts up to 2 hours per file. For lectures > 115 min, `kural_core` splits audio on the lowest-energy Silero VAD silence within `110–115 min`, transcribes chunks in parallel, and stitches offsets seamlessly.
4. **Script Switcher Without Re-Billing:** `sarvam:saaras:v4` runs once in `codemix`. If the user clicks `Native`, `Translit`, or `English` in the Read UI, a fast low-cost LLM (or local Ollama / Gemini Flash) transforms segments lazily by chapter and caches results in `transcript_segments.text_{native,translit,english}` — never re-running paid ASR.

### 4.3 Explicit Handling of Word- vs. Chunk-Level Timestamp Discrepancy

Research flagged a discrepancy between Sarvam's product page and API docs regarding word- vs. chunk-level timestamps on `saaras:v4`, and `Kapture V3`, Gemini, and some WebVTT captions emit chunk-level timestamps only. Kural treats timestamp granularity as a **first-class typed contract**:

- **`word`:** Provider returned exact word spans (`words_json` populated). Used directly by Read highlighting, Pace Tier B word-boundary guardrails, and Pace Tier C syllable-rate curve.
- **`chunk`:** Provider returned utterance/segment spans only (`start_ms`, `end_ms`). Read mode works cleanly at sentence/utterance granularity.
- **`interpolated` (Forced Alignment / Acoustic Recovery):** Whenever Pace Tier C (syllable-rate adaptive speed) or Filler Trimming runs on a `chunk`-only transcript:
  1. **If local M4 Pro daemon is online:** Run lightweight local CTC forced alignment (`IndicConformer` / `wav2vec2` frame posteriors) or Silero VAD speech-island alignment inside each chunk to recover sub-second speech vs. pause distribution.
  2. **If cloud/CPU-only:** Compute acoustic syllable-nucleus density (RMS envelope peaks in 300–3000 Hz speech band) combined with character-length proportional mapping inside active VAD regions.
  - Persist `timestamp_granularity = "interpolated"` so the UI transparently badges *"Adaptive cadence (acoustic estimate)"* and disables word-exact filler cutting (preventing clipped Tamil/Sanskrit words).

---

## 5. Strictly ToS-Safe LLM Router

### 5.1 Non-Negotiable ToS Policy

> **Hard Invariant:** Kural Video Studio **explicitly prohibits** wrapping Google Antigravity (`agy -p`, Antigravity OAuth), harvesting or spoofing Anthropic Claude consumer session tokens (`~/.claude` extraction, `CLIProxyAPI`), or any reverse-engineered consumer OAuth proxy. Every provider must use a documented, vendor-sanctioned integration path. This invariant is enforced via a static provider allowlist (`ALLOWED_LLM_PROVIDERS`) and a CI security test that fails on prohibited binaries/endpoints.

### 5.2 Sanctioned Provider Adapters

| Provider ID | Auth / Mechanism | Where It Runs | Cost / Limits | Setup & Notes |
|---|---|---|---|---|
| `openai_byok` | Standard `OPENAI_API_KEY` | Cloud / Local | Pay-as-you-go | Scoped project key (`kural-llm-yyyymmdd`) |
| `anthropic_byok` | Standard `ANTHROPIC_API_KEY` (incl. Claude Max/Ultra/Team monthly Console API credits) | Cloud / Local | Pay-as-you-go / monthly credit pool | Official Anthropic SDK |
| `gemini_byok` | `GEMINI_API_KEY` (Google AI Studio paid zero-training tier) | Cloud / Local | Low token cost; 1M context fits 3-hr talks in 1 shot | Preferred single-pass long-lecture summarizer |
| `openrouter_byok` | `OPENROUTER_API_KEY` | Cloud / Local | Pay-as-you-go | Any OpenAI-compatible model |
| `openai_siwc` | **Official *Sign in with ChatGPT* (SIWC)** OAuth 2.0 + PKCE ("plan usage" for open-source & locally hosted apps, sanctioned Sep 2026) | Local Daemon / User's Self-Hosted Instance | Included in user's ChatGPT Plus/Pro weekly cap | Tokens stored encrypted in OS Keychain / local encrypted store; UI links directly to ChatGPT Settings → Usage cap |
| `claude_cli` | **Unmodified local `claude -p`** subprocess (`claude -p --output-format stream-json --no-session-persistence`) using user's own `claude auth login` | **Local M4 Pro Daemon ONLY** | Included in user's Claude Pro/Max plan | `asyncio.create_subprocess_exec` (no shell); never reads credential files; never exposed to other users |
| `ollama` | Local HTTP `http://127.0.0.1:11434` | Local M4 Pro / Extension direct | **$0** | Guided CORS setup + live probe in Settings |
| `lmstudio` | Local OpenAI-compatible `http://127.0.0.1:1234/v1` | Local M4 Pro / Extension direct | **$0** | Guided **Enable CORS** toggle check in Settings |
| `apple_fm` / `mlx_local` | Lightweight local Swift companion (`kural-apple-bridge` on `127.0.0.1:8743`, per-launch bearer secret) calling macOS 26 `FoundationModels` / `mlx-lm` | Local M4 Pro (macOS 26.7.6) | **$0** | Bridges browser/extension & Python daemon to Apple Silicon native models |

### 5.3 Local CORS & Companion Setup UX (Built Into Settings Hub)

- **Ollama:** Settings displays a one-click copy command and live status indicator (`Connected` / `CORS Blocked` / `Offline`):
  ```bash
  launchctl setenv OLLAMA_ORIGINS "chrome-extension://*,https://kural.pragnyalabs.com,http://localhost:*"
  # Restart Ollama app, then click "Test Connection"
  ```
- **LM Studio:** Settings probes `GET http://127.0.0.1:1234/v1/models`; on CORS failure displays exact steps: *LM Studio → Developer tab → Start Server → Enable CORS*.
- **Apple Foundation Models / MLX:** `kural_daemon` manages the `kural-apple-bridge` child process automatically on macOS 26+ and proxies requests cleanly to the Web PWA / Extension over the authenticated daemon channel.

### 5.4 Long-Lecture Context Strategy

- **Single-pass path (context ≥ 64k — Gemini, OpenAI, Anthropic):** Sends full timestamped transcript + `keyterms` glossary + selected `prompt_template` in one call, requesting structured JSON/Markdown with clickable `[HH:MM:SS]` anchors.
- **Map-Reduce path (small local Ollama / LM Studio / Apple FM models with 4k–32k context):** Splits transcript on natural silence/topic boundaries into ~12-minute overlapping windows (15 s overlap), maps per-chunk structured notes, and reduces into unified chapters + takeaways + quotes.

---

## 6. Three-Tier Natural Pacing Pipeline

Core thesis: **Honest cadence over naive 2x speed.** Never cut pauses to `0.00 s` (which destroys rhetorical pacing in discourses), preserve `0.15–0.40 s` natural breaths, and smooth all transitions.

```mermaid
flowchart LR
    A["Cached Audio/Video +<br/>Transcript Timestamps"] --> TA["Tier A: Live Browser ($0)<br/>Silero VAD ONNX + AudioWorklet<br/>Smooth playbackRate ramp"]
    A --> TB["Tier B: Rendered Pause-Cut ($0 Local)<br/>Silero VAD -> Breath-Padded EDL<br/>FFmpeg/auto-editor + sonic/signalsmith<br/>MP4 + Car M4A + Private RSS"]
    TB --> TC["Tier C: Adaptive Cadence Curve<br/>Rolling syllable rate r(t)<br/>Slow parts faster, fast parts calm<br/>Exact orig_ms <-> paced_ms map"]
```

### 6.1 Tier A — Live Browser Smart Pacing ($0, Extension + Web PWA)

- **Signal Chain:** `<video>`/`<audio>` → `MediaElementAudioSourceNode` → `AudioWorkletNode` (250 ms lookahead ring buffer, 16 kHz downsample) → Web Worker running **Silero VAD v5 ONNX** (`onnxruntime-web` WASM SIMD, ~2 MB, < 2 ms per 32 ms frame).
- **3-State Cadence Controller:**
  1. `SPEECH`: Plays at `base_speed` (default `1.20x`, range `0.85x–1.75x`), `media.preservesPitch = true`.
  2. `BREATH_HOLD`: When speech drops below VAD threshold (`0.50`), holds `base_speed` for `pause_floor_ms` (default `220 ms`, configurable `150–400 ms`) so natural breaths and comma pauses remain intact.
  3. `SILENCE_RAMP`: If silence continues past `pause_floor_ms`, smoothly ramps `playbackRate` over `80 ms` up to `silence_speed` (default `2.6x`, range `1.5x–4.0x`). The instant speech onset is detected in the lookahead buffer, ramps down over `40 ms` so initial consonants of Tamil/Sanskrit/English words are never swallowed.
- **CORS/DRM Fallback:** If a page's video stream is DRM-protected or cross-origin tainted (preventing `MediaElementAudioSourceNode` capture), Tier A automatically degrades to **Timeline Map Pacing**: uses cached backend Silero VAD / transcript pause intervals to schedule `video.playbackRate` ramps via `requestAnimationFrame` with zero audio distortion.

### 6.2 Tier B — Rendered Pause-Cut MP4, Car M4A & Private RSS ($0 Local M4 Pro)

1. **VAD Speech-Island Extraction (`kural_pacing.vad`):**
   - Extract 16 kHz mono WAV via `ffmpeg`.
   - Run local `silero-vad` ONNX (CPU on M4 Pro processes 1 hr of audio in **~6–10 seconds**). Unlike raw dB silence thresholds, Silero VAD accurately separates speech from background tambura drone, room reverb, or audience murmur.
2. **Breath-Safe Edit Decision List (`kural_pacing.edl`):**
   - Merge speech islands separated by `< pause_floor_s` (`0.15–0.40 s`, default `0.22 s`).
   - For silences `> pause_floor_s`: keep `breath_pad_s` (`0.08 s`) before/after speech and compress or trim only the excess dead air (either hard-cut to `pause_floor_s` or speed-compress silence at `3.0x` so background ambiance never drops abruptly to digital zero!).
   - Optional **Filler Trimming** (off by default for Indic/Sanskrit discourses; enabled only when `timestamp_granularity == "word"` and confidence ≥ `0.85`).
3. **Pitch-Safe Audio Time-Stretch & Micro-Crossfades (`kural_pacing.stretch`):**
   - **Speech-only default:** `sonic` (Apache-2.0) — crisp formants up to 2.0× with minimal metallic ringing.
   - **Music/Tambura-present mode:** `signalsmith-stretch` (MIT) — phase-coherent spectral stretch that keeps background tanpura/bhajans in tune without warble.
   - Splice all cuts with **15 ms triangular micro-crossfades** (`acrossfade=d=0.015:c1=tri:c2=tri`) to eliminate click/pop transients.
4. **Deliverables & Timeline Remapping:**
   - **Car M4A:** AAC-LC 96–128 kbps (~45–55 MB/hr), EBU R128 loudness normalized to **`-16 LUFS`** (`ffmpeg loudnorm` two-pass) for noisy car cabins, embedded thumbnail cover art, and **remapped MP4/M4A chapter markers**.
   - **Paced MP4:** Hardware-accelerated H.264 via Apple VideoToolbox (`-c:v h264_videotoolbox -b:v ...`) on M4 Pro (5–10× real-time), using `auto-editor` or exact FFmpeg `trim`/`setpts` filtergraph synchronized with the audio EDL.
   - **Private Podcast RSS Feed:** `GET /rss/{secret_token}/feed.xml` serves valid RSS 2.0 + iTunes tags pointing to `/rss/{secret_token}/media/{render_job_id}.m4a` with full HTTP `206 Partial Content` (`Accept-Ranges: bytes`) support for Apple Podcasts, Overcast, Pocket Casts, and CarPlay.

### 6.3 Tier C — Syllable-Rate-Adaptive Speed Curve

Naive constant `1.5x` makes slow contemplative speakers tolerable but turns rapid Sanskrit verse recitations or fast English tangents into unintelligible chipmunk speech. Tier C equalizes perceived cadence:

1. **Compute Local Speech Rate $r(t)$:** Over a sliding `2.0 s` speech-only window, count syllables per second using word timestamps (syllable estimator supporting Latin + Devanagari/Tamil *akshara* vowel-nucleus counting) — or acoustic envelope syllable-nucleus peaks when `timestamp_granularity == "interpolated"`.
2. **Compute Clamped Target Curve:**
   $$s_{\text{raw}}(t) = \operatorname{clamp}\!\left(\frac{R_{\text{target}}}{r(t)},\; s_{\min},\; s_{\max}\right)$$
   Defaults: $R_{\text{target}} = 5.2\text{ syl/s}$ (user slider `4.0–6.5`), $s_{\min} = 0.95\text{x}$, $s_{\max} = 1.65\text{x}$.
3. **Temporal Smoothing:** Apply a zero-phase Gaussian / EMA smoothing filter ($\tau = 1.2\text{ s}$, max rate-of-change `0.15x / sec`) so the listener never hears sudden gear shifts.
4. **Time-Varying Render & Sync Map:** Quantize curve into `0.5 s` control frames fed into `signalsmith-stretch` / `sonic` streaming API, emitting an exact monotonic piecewise-linear mapping `time_map_json = [[orig_ms, paced_ms], ...]` saved on `render_jobs` so clicking any transcript word seeks to the exact remapped timestamp (`≤ 50 ms` drift).

---

## 7. Voice & Opt-In GPU Lip-Sync Studio (`backend/kural_voice`)

### 7.1 Mandatory 30-Second Preview & Cost Confirmation Gate

**Rule:** No one-tap spend. Full-length accent conversion or GPU lip-sync **cannot** execute until the user has heard/seen a 30-second sample and explicitly confirmed the dollar estimate.

```mermaid
sequenceDiagram
    actor User
    participant Web as Web Studio (/app)
    participant Voice as kural_voice API
    participant Budget as CostLedger / BudgetGuard
    participant Vendor as Accent / GPU Provider

    User->>Web: Pick provider, sliders, chapter range, click "Generate 30s Preview"
    Web->>Voice: POST /api/voice/jobs/preview
    Voice->>Budget: Compute exact 30s preview cost + full-range upper-bound estimate
    Budget-->>Voice: Preview OK (e.g. $0.05) + Full Est ($1.40)
    Voice->>Vendor: Process 30s speech-dense slice only
    Vendor-->>Voice: 30s preview asset
    Voice-->>Web: {job_id, preview_url, estimated_cost_usd, confirmation_token (15m TTL)}
    User->>Web: Listen/watch 30s A/B vs original, click "Confirm & Run ($1.40 max)"
    Web->>Voice: POST /api/voice/jobs/{id}/confirm {confirmation_token, approved_max_cost_micros}
    Voice->>Voice: Verify token hash, TTL, non-null preview_asset_path, DB CHECK constraint
    Voice->>Vendor: Execute full/chapter range async job (SSE progress)
    Vendor-->>Voice: Final audio/video + actual cost -> CostLedger
```

### 7.2 Audio-First Accent Conversion & Re-Voicing Providers

| Provider ID | Capability & Controls | Best Use Case | Est. Rate (Dec 2026) | Implementation Notes |
|---|---|---|---|---|
| `elevenlabs_vc_v2` | 48 kHz speech-to-speech with **Accent (0–100%)**, **Melody (0–100%)**, **Cadence (0–100%)** sliders (`US/UK/AU/CA/IN/NG/SC/ZA`) | Softening Indian/regional accent while keeping speaker's vocal identity | ~1,000 cr/min (~$0.16–$0.20/min) | Split on VAD silences into ≤ 3 min chunks; crossfade & LUFS-match output |
| `krisp_ac` | Real-time Indian/LatAm/African English → North American English | Fast, low-latency English-only accent smoothing | Usage/plan-based ($8–$15/mo tiers) | Audio-only; best when input is pure English |
| `sarvam_dub` | Speaker-preserving Indic ↔ English dubbing (10 Indic langs + EN) with **native duration control** | Re-voicing Tamil/Hindi talks to English (or vice versa) without timing stretch | Verify console rate before live run | Uses Sarvam's native duration shaping rather than crude time-stretch |
| `fish_s2_pro` | 5-second speaker voice cloning + word-level pacing control | Re-voicing edited transcripts using existing `FISH_API_KEY` | Metered API | Extracts cleanest 10 s speaker reference via Silero VAD + SNR scorer |

### 7.3 Opt-In Serverless GPU Lip-Sync Workers

Hetzner CX33 is CPU-only and M4 Pro is not meant for 1-hour diffusion video renders. Lip-sync is **off by default** (default output is audio-only M4A or audio-replaced MP4) and runs on opt-in pay-per-second serverless GPU:

1. **`musetalk_1_5` (Primary Open-Source — Pure MIT code + weights):**
   - **Host:** Modal (preferred for Python ergonomics & 0-idle billing) or RunPod Serverless, targeting **NVIDIA L4 / T4 / A10G** (MuseTalk 1.5 needs only **6–8 GB VRAM** and runs at **30+ fps** on 256×256 face crops).
   - **Smart Talking-Head Pre-Filter (Cost Saver):** Before dispatching frames to GPU, local/server FFmpeg + lightweight face detector (`MediaPipe` / `YuNet` MIT — avoiding InsightFace `buffalo_l` non-commercial license!) segments the video into `talking_head` vs `slides_or_broll`. Only `talking_head` ranges are sent to MuseTalk; slides and b-roll pass through untouched — cutting GPU cost by **40–80%** on lectures.
   - **Estimated GPU Cost:** ~$0.03–$0.08 per talking-head minute on Modal L4 (~$0.80/hr GPU, ~2–4× real-time including decode/encode overhead).
2. **`heygen` (Turnkey Commercial Fallback):**
   - HeyGen Video Translate API (`$0.81/min` Speed, `$1.50/min` Precision) for users who prefer zero serverless GPU deployment and explicitly confirm the higher estimate (recommended for short 2–10 min clips, not 2-hr lectures).

---

## 8. Hybrid Auth, Compute Router & Deploy (`kural.pragnyalabs.com`)

### 8.1 Web Surface & Auth Model

- **`/` (Public Landing Page):** Static React route served with `Cache-Control: no-transform` (prevents Cloudflare email-obfuscation script from breaking CSP). Includes product overview, interactive **pre-baked static demo** (zero backend compute/API spend for anonymous visitors), GitHub MIT link, and Chrome/Comet extension install guide.
- **`/app/*` (Login-Gated Studio):**
  - Single-owner bootstrap via `KURAL_ADMIN_EMAIL` + Argon2id `KURAL_ADMIN_PASSWORD_HASH` (plus optional WebAuthn/Passkey enrollment for instant Touch ID / Face ID sign-in on Mac & iPhone).
  - Web app uses `HttpOnly; Secure; SameSite=Lax` opaque session cookies (stored hashed in `sessions`).
  - Chrome/Comet MV3 extension authenticates via scoped **Personal Access Token (PAT)** (`Authorization: Bearer kural_pat_...`, created in `/app/settings` with one-click copy or `chrome.identity` localhost callback).
- **`/rss/{token}/feed.xml` & `/rss/{token}/media/{id}.m4a`:** Capability URL with 256-bit random token (stored as SHA-256 hash in DB; rotatable anytime in Settings). Serves `audio/mp4` with `Accept-Ranges: bytes`.

### 8.2 Tailscale M4 Pro Daemon Pairing & Hybrid Compute Router

```mermaid
flowchart LR
    subgraph Mac["Local MacBook M4 Pro (24 GB, macOS 26.7.6)"]
        D["kural_daemon (launchd)<br/>127.0.0.1:8742 + Tailscale"]
        L1["yt-dlp / ffmpeg / VideoToolbox"]
        L2["IndicConformer / Shruti / Kikiwake"]
        L3["claude -p / Ollama / LM Studio / Apple FM"]
        D --> L1 & L2 & L3
    end

    subgraph Hetzner["Hetzner CX33 (4 vCPU, 8 GB RAM, 100.105.162.30)"]
        NGX["nginx (443, Full strict SSL)<br/>+ Umami first-party /u/"]
        API["kural_api (127.0.0.1:8080)<br/>SQLite WAL + Compute Router"]
        NGX --> API
    end

    CF["Cloudflare Proxy<br/>(100s timeout, 100MB cap)"] --> NGX
    API <-->|"Tailscale direct (100.x.y.z)<br/>+ Authenticated Outbound WS"| D
```

- **Daemon Pairing Protocol:**
  1. Owner opens `/app/settings → Compute & Devices → Pair Local Daemon` to mint a 10-minute one-time pairing token.
  2. On M4 Pro: `uv run kural-daemon pair --server https://kural.pragnyalabs.com --token <tok>` generates a local Ed25519 keypair, stores the signed device credential in macOS Keychain (or `~/.kural/daemon.env` `chmod 600`), and installs a `launchd` plist (`com.pragnyalabs.kural-daemon`).
  3. Daemon opens a persistent outbound authenticated **WebSocket control channel** to Hetzner (`wss://kural.pragnyalabs.com/api/daemon/ws`, heartbeat every 20 s; online if last ping `< 45 s`) AND advertises its Tailscale IP (`http://<mac>.tail4ce503.ts.net:8742`) for direct high-speed media sync bypassing Cloudflare completely.
- **Automatic Compute Routing Matrix:**

| Task | `auto` (Mac Online) | `auto` (Mac Offline / Travelling) | `local_only` | `cloud_only` |
|---|---|---|---|---|
| YT/X Ingestion (non-extension) | **M4 Pro `yt-dlp` ($0)** | **Supadata fallback** (if within budget cap) | Queue `waiting_daemon` | Supadata |
| Indic ASR | Sarvam / Gemini (or local `IndicConformer` if chosen) | Sarvam / Gemini | Local `IndicConformer` / `Shruti` | Sarvam / Gemini |
| LLM Summary | Local (`claude -p` / `Ollama` / `Apple FM`) or Cloud per template | Cloud (`SIWC` / `BYOK`) | Local only (queue if offline) | Cloud (`SIWC` / `BYOK`) |
| Car M4A Pace Render | **M4 Pro FFmpeg ($0, ~15 s/hr)** | **Hetzner CPU** (`nice -n 15`, max 1 concurrent, audio-only ≤ 2 hr) | Queue `waiting_daemon` | Hetzner CPU (audio-only) |
| 1080p Paced MP4 Render | **M4 Pro VideoToolbox ($0, ~45 s/hr)** | **Queue `waiting_daemon`** (never melt shared CX33 CPU!) | Queue `waiting_daemon` | Disabled on CX33 (warn user) |
| GPU Lip-Sync (`MuseTalk 1.5`) | Modal/RunPod serverless GPU (opt-in) | Modal/RunPod serverless GPU (opt-in) | Disabled | Modal/RunPod / HeyGen |

### 8.3 Cloudflare 100 s Timeout & 100 MB Upload Cap Strategy

1. **No Synchronous Long Requests:** Every ingest, ASR, render, and voice endpoint returns `202 Accepted` with `{job_id}` in `< 300 ms`. Progress streams via Server-Sent Events (`GET /api/events/jobs/{id}` with `: keepalive\n\n` every 15 s and `proxy_buffering off;` in nginx) with automatic fallback to `GET /api/jobs/{id}` polling every 3 s.
2. **Resumable 20 MB Chunked Uploads:** Any file transfer crossing Cloudflare (e.g., manual upload or non-Tailscale remote upload) splits into **20 MB chunks** (5× safety margin under Cloudflare's 100 MB cap):
   - `POST /api/uploads/init` → `{upload_id, chunk_size: 20971520}`
   - `PUT /api/uploads/{upload_id}/parts/{part_number}` (with `Content-SHA256`)
   - `POST /api/uploads/{upload_id}/complete` → assembles file atomically and creates `MediaRef`.
   - When syncing finished M4A/MP4 artifacts between M4 Pro and Hetzner, transfers run **directly over Tailscale** (`100.105.162.30`), avoiding Cloudflare caps altogether.

### 8.4 Hetzner CX33 Production Deploy Specification

Following `~/.agents/hetzner-server.md` conventions:

1. **Port Selection:** Verify free port via `ssh hetzner-agent 'sudo ss -ltnp | grep LISTEN'` before first deploy (target `127.0.0.1:8080`; 8060 is `sandhya-feedback`, 8070 is `tabla`).
2. **Build Locally, Ship Artifacts:** Never run Vite/pnpm builds on CX33. Run `pnpm --filter @kural/web build` on Mac, then sync tracked files + `apps/web/dist`:
   ```bash
   git ls-files -z | rsync -az --from0 --files-from=- ./ hetzner-agent:apps/kural-video-studio/
   rsync -az --delete apps/web/dist/ hetzner-agent:apps/kural-video-studio/apps/web/dist/
   ssh hetzner-agent 'cd ~/apps/kural-video-studio/backend && ~/.local/bin/uv sync --frozen'
   ```
3. **Systemd Service (`/etc/systemd/system/kural-video-studio.service`):**
   ```ini
   [Unit]
   Description=Kural Video Studio API & Web
   After=network-online.target
   Wants=network-online.target

   [Service]
   User=agent
   WorkingDirectory=/home/agent/apps/kural-video-studio/backend
   EnvironmentFile=/home/agent/apps/kural-video-studio/.env
   ExecStart=/home/agent/.local/bin/uv run uvicorn kural_api.main:app --host 127.0.0.1 --port 8080 --workers 1
   Restart=always
   RestartSec=3
   NoNewPrivileges=true
   MemoryMax=1536M

   [Install]
   WantedBy=multi-user.target
   ```
   *(Single worker keeps SQLite WAL writes serialized and keeps RSS well below shared 8 GB CX33 RAM headroom.)*
4. **Nginx, TLS & Umami Analytics:**
   - Wildcard `*.pragnyalabs.com` already resolves via Cloudflare (Full strict SSL) — **no DNS change required**.
   - Provision site & Let's Encrypt cert: `ssh hetzner-agent 'sudo new-site kural 8080'` (requires one-time first-deploy confirmation from owner).
   - Add inside `/etc/nginx/sites-available/kural.pragnyalabs.com.conf` 443 server block:
     - `include snippets/umami-first-party.conf;`
     - `client_max_body_size 50m;`
     - `location /api/events/ { proxy_buffering off; proxy_cache off; proxy_read_timeout 90s; ... }`
   - Validate with `sudo nginx -t && sudo systemctl reload nginx` (never `restart`).
   - Register `kural.pragnyalabs.com` in Umami and inject `<script defer src="/u/p.js" data-website-id="<id>" data-domains="kural.pragnyalabs.com"></script>` on public `/` and route-only paths in `/app` (never sending video IDs or RSS tokens).
5. **Secrets Management (`~/.agents/api-keys.md`):**
   - Server secrets live exclusively in `/home/agent/apps/kural-video-studio/.env` (`chmod 600`), never committed, never in systemd unit files.
   - Local Mac daemon secrets live in `/Users/sreenivasanac/SoftwareProjects/kural-video-studio/.env` (`chmod 600`, gitignored) or macOS Keychain.
   - **Environment variable names only (never values):**
     - Core/Auth: `KURAL_SECRET_KEY`, `KURAL_ADMIN_EMAIL`, `KURAL_ADMIN_PASSWORD_HASH`, `KURAL_DB_URL`, `KURAL_MEDIA_DIR`, `KURAL_DAEMON_SIGNING_KEY`
     - Ingestion/ASR: `SUPADATA_API_KEY`, `SARVAM_API_KEY`, `KAPTURE_API_KEY`
     - LLM (BYOK & SIWC): `GEMINI_API_KEY`, `OPENAI_API_KEY`, `OPENAI_SIWC_CLIENT_ID`, `ANTHROPIC_API_KEY`, `OPENROUTER_API_KEY`
     - Voice & GPU (opt-in): `ELEVENLABS_API_KEY`, `FISH_API_KEY`, `KRISP_API_KEY`, `MODAL_TOKEN_ID`, `MODAL_TOKEN_SECRET`, `HEYGEN_API_KEY`
   - Any newly minted API keys follow `<project>-<purpose>-<yyyymmdd>` naming, ≤ 90-day expiry where supported, delivered via `locker` and recorded in `~/.agents/key-ledger.md`.

---

## 9. Configurability & 3-Layer Settings Contract

### 9.1 Precedence Resolution

```text
EffectiveVideoConfig = deep_merge(
    SYSTEM_DEFAULTS,
    global_settings,               # Layer 3: Settings & Module Hub
    matched_channel_preset,        # Layer 1/3: Auto-matched creator preset
    selected_quick_preset,         # Layer 1: One-tap preset pill on video header
    video.overrides_json,          # Layer 2: Contextual per-video override drawer
)
```

### 9.2 Concrete Pydantic v2 Schema (All 7 Confirmed v1 Configurable Features)

```python
from typing import Literal
from pydantic import BaseModel, Field

class PacingConfig(BaseModel):
    """Feature 4: Fine-grained pacing sliders & presets."""
    base_speed: float = Field(1.20, ge=0.75, le=2.00)
    pause_floor_ms: int = Field(220, ge=150, le=500)      # Never 0 ms; preserves natural breaths
    breath_pad_ms: int = Field(80, ge=30, le=200)
    silence_speed: float = Field(2.60, ge=1.25, le=4.00)
    vad_threshold: float = Field(0.50, ge=0.20, le=0.85)
    filler_trim_enabled: bool = False                     # Requires word timestamps + opt-in
    adaptive_curve_enabled: bool = True                   # Tier C syllable-rate equalization
    target_syllables_per_sec: float = Field(5.2, ge=3.5, le=7.0)
    adaptive_min_speed: float = Field(0.95, ge=0.80, le=1.20)
    adaptive_max_speed: float = Field(1.65, ge=1.20, le=2.20)
    stretch_engine: Literal["sonic", "signalsmith"] = "sonic"

class CarExportConfig(BaseModel):
    """Feature 5: Car / audio-only fast export (M4A + private podcast RSS)."""
    enabled: bool = True
    audio_bitrate_kbps: Literal[64, 96, 128, 192] = 128
    target_lufs: float = Field(-16.0, ge=-20.0, le=-12.0)
    embed_chapters: bool = True
    auto_publish_to_rss: bool = True

class ComputeAndBudgetConfig(BaseModel):
    """Feature 6: Per-job cost cap & auto compute router."""
    compute_policy: Literal["auto", "local_only", "cloud_only"] = "auto"
    allow_supadata_fallback: bool = True
    max_auto_spend_usd: float = Field(0.50, ge=0.0, le=5.0)
    require_confirm_above_usd: float = Field(0.50, ge=0.0, le=10.0)
    daily_cap_usd: float = Field(3.00, ge=0.0, le=50.0)
    monthly_budget_usd: float = Field(15.00, ge=1.0, le=200.0)

class BatchQueueDefaults(BaseModel):
    """Feature 7: Playlist & channel batch queue defaults."""
    default_stages: list[Literal["ingest", "asr", "summary", "car_m4a"]] = [
        "ingest", "asr", "summary"
    ]
    max_items_per_playlist: int = Field(25, ge=1, le=200)
    concurrency_local: int = Field(2, ge=1, le=4)
    concurrency_cloud: int = Field(1, ge=1, le=2)
    max_item_cost_usd: float = Field(0.50, ge=0.0, le=5.0)
    max_queue_cost_usd: float = Field(3.00, ge=0.0, le=25.0)

class DeviceModulesConfig(BaseModel):
    """Feature 3: Toggleable feature modules per device."""
    device_profile: Literal["extension_desktop", "web_desktop", "pwa_mobile"]
    read: bool = True
    live_pace: bool = True
    render_pace: bool = True
    car_audio: bool = True
    voice_accent: bool = False          # Off by default on extension; toggleable in Studio
    voice_lipsync: bool = False         # Opt-in only
    batch_queue: bool = True

class EffectiveVideoConfig(BaseModel):
    """Resolved contract merged across Layer 3 -> Layer 1 -> Layer 2."""
    # Feature 1: Channel presets & custom keyterm packs
    channel_preset_id: str | None = None
    keyterm_pack_id: str | None = None
    extra_keyterms: list[str] = Field(default_factory=list, max_length=50)
    asr_provider_chain: list[str] = ["captions", "sarvam:saaras:v4", "gemini-3.5-flash", "indicconformer"]
    asr_mode: Literal["codemix", "transcribe", "translate", "translit", "verbatim"] = "codemix"
    enable_kikiwake_router: bool = True

    # Feature 2: Custom summary prompt templates & views
    prompt_template_id: str = "tpl_discourse_study"
    llm_provider_chain: list[str] = ["gemini_byok", "openai_siwc", "claude_cli", "ollama"]
    default_script_view: Literal["codemix", "native", "translit", "english"] = "codemix"

    # Features 4, 5, 6
    pacing: PacingConfig = Field(default_factory=PacingConfig)
    car_export: CarExportConfig = Field(default_factory=CarExportConfig)
    compute_budget: ComputeAndBudgetConfig = Field(default_factory=ComputeAndBudgetConfig)

    # Layer 2 per-video range scoping
    chapter_range_start_ms: int | None = None
    chapter_range_end_ms: int | None = None
```

### 9.3 Deferred Exports (Explicitly Out of v1 Scope)

- **Obsidian Vault Export & Kosha Bookmark Export** are **deferred past v1** per locked product scope.
- V1 ships clean Markdown / SRT / VTT / JSON downloads and Private RSS M4A enclosures behind a minimal `ExportTarget` plugin interface so v1.1 can add Obsidian and Kosha adapters without schema or UI redesign.

---

## 10. Verification Matrix, Cost/Latency Model & Milestones (M1–M4)

### 10.1 Exact Cost & Latency Estimates Per Run

*(Based on Dec 2026 verified vendor rates; personal monthly target `< $15/mo`.)*

| Workload Scenario | Pipeline Path | Est. Wall-Clock Latency | Est. API/Cloud Cost |
|---|---|---|---|
| **60-min English Tech Talk** (Read + Live Pace) | Extension `captions` ($0) + `Gemini 3.5 Flash` or `SIWC`/`Ollama` summary + Live VAD Pace | **4–12 s** | **$0.00 – $0.02** |
| **60-min Indic Discourse** (Dushyanth Sridhar / Swami Sarvapriyananda — Read + Car M4A) | Local `yt-dlp` ($0) + `Sarvam saaras:v4` `codemix` + 50 keyterms (~$0.31) + `Gemini 3.5 Flash` summary (~$0.03) + Local M4 Pro Car M4A (~15 s) | **90–150 s** (async) | **~$0.34** |
| **60-min Indic Discourse (Zero-Cost Local)** | Local `yt-dlp` + `IndicConformer` (600M M4 Pro) + `Ollama` / `claude -p` + Local Car M4A | **3–5 min** | **$0.00** |
| **15-min X Video (Travelling, Mac Asleep)** | `Supadata` AI transcript (30 cr) or `Sarvam` (~$0.08) + `Gemini Flash` (~$0.01) + Hetzner Car M4A (~25 s) | **45–90 s** | **~$0.09 – $0.25** |
| **60-min Pause-Cut 1080p MP4** (Local M4 Pro) | `silero-vad` (~8 s) + `sonic`/`signalsmith` + `h264_videotoolbox` | **45–90 s** | **$0.00** |
| **30-sec Voice Accent Preview** (`ElevenLabs VC v2`) | Mandatory preview slice (500 cr) | **5–12 s** | **~$0.08 – $0.10** |
| **10-min Chapter Accent Only** (`ElevenLabs VC v2`) | Confirmed chapter subset (10k cr) | **30–60 s** | **~$1.60 – $2.00** |
| **10-min Chapter Accent + `MuseTalk 1.5` Lip-Sync** (50% talking head) | `ElevenLabs VC v2` + Modal L4 GPU (5 min talking head @ 30+ fps) | **2–4 min** | **~$1.80 – $2.40** |
| **10-min Turnkey `HeyGen` Speed** | HeyGen Video Translate API ($0.81/min) | **3–6 min** | **$8.10** |

**Monthly Personal Budget Check:** 25 one-hour Indic discourses via Sarvam (`~$8.50`) + 60 English talks via free captions/local LLM (`$0–$1.00`) + occasional 30 s Voice previews & selective chapter accent runs (`~$2–$4`) = **`~$11–$13.50/mo`** (comfortably under the `$15/mo` cap, with hard budget guards preventing surprises).

### 10.2 Milestones (M1–M4)

| Milestone | Scope & Deliverables | Exit Criteria |
|---|---|---|
| **M1 — Foundation, Ingestion, Indic ASR & Read Studio** | Monorepo (`pnpm` + `uv`), SQLite WAL + Alembic, OpenAPI → `shared-types` codegen, 3-tier ingestion (`extension` → `yt-dlp` → `Supadata`), Pluggable ASR (`captions`, `sarvam:saaras:v4` `codemix` + keyterms, `gemini`, `indicconformer`, `shruti`), ToS-safe LLM router (`BYOK`, `SIWC`, `claude -p`, `Ollama`, `LM Studio`), Read UI (Web PWA + Slim Extension), Channel Presets, Keyterm Packs & Prompt Templates. | Real 5-min Dushyanth Sridhar & Swami Sarvapriyananda clips transcribe with keyterm recall ≥ 90%, stream structured summaries, and render cleanly in Devanagari/Tamil/Latin across desktop & 390 px mobile. |
| **M2 — 3-Tier Pacing, Local Daemon & Car RSS** | Tier A live Silero VAD ONNX + WebAudio pacing in Extension & Web ($0); `kural_daemon` Tailscale/WS pairing + Hybrid Compute Router; Tier B rendered Pause-Cut MP4 (`h264_videotoolbox`) + `-16 LUFS` Car M4A + Private RSS podcast feed; Tier C syllable-rate-adaptive speed curve + `time_map_json` synced seek; Device Module Hub toggles. | Live browser pacing runs glitch-free on YT & X; Car M4A plays in Apple Podcasts/Overcast via private RSS with working chapters & `≤ 50 ms` transcript sync drift; automatic Mac → Hetzner fallback verified. |
| **M3 — Batch Queue, Voice Studio & Apple Native Bridge** | Playlist & channel batch queue (pause/resume, retry backoff, per-item & per-queue budget caps); decoupled `kural_voice` package with DB-enforced 30 s preview + confirmation token gate; `ElevenLabs VC v2`, `Krisp`, `Sarvam Dub`, `Fish Audio S2.1 Pro`; opt-in Modal/RunPod `MuseTalk 1.5` (with talking-head pre-filter) + `HeyGen`; macOS 26 `kural-apple-bridge` Swift helper (`FoundationModels`/`MLX`); optional `Kikiwake` router. | Impossible to trigger full Voice/GPU spend via API without preview + token; batch queue stops accurately at budget cap; `kural_voice` passes standalone FastAPI mount test with zero `kural_api`/`kural_pacing` imports. |
| **M4 — Hardening, Production Deploy & MIT Release** | Auth hardening (Argon2id/Passkey, PAT scopes, CSP + `no-transform`), Playwright E2E (`1440`/`768`/`390`) + MV3 extension smoke suite, `impeccable detect` design/a11y audit, `cr-review --deep --agent`, Hetzner CX33 deploy (`kural.pragnyalabs.com` + Umami first-party), live desktop/phone/CarPlay verification, `docker-compose.yml` & MIT README. | Zero console errors, all tests green, CodeRabbit clean, live HTTPS at `https://kural.pragnyalabs.com` passes end-to-end check on desktop & phone. |

### 10.3 Verification Matrix

| Layer | Check / Suite | Pass Criteria |
|---|---|---|
| **Backend Unit & Contract** | `uv run pytest` (core, pacing, voice, daemon, api) | 100% pass; Pydantic ↔ Zod roundtrip parity; CI import-linter proves `kural_voice` imports only `kural_core.contracts`; ToS-guard test confirms zero prohibited OAuth/CLI wrappers |
| **Real Indic Fixture Accuracy** | Golden 3–5 min public clips: (1) Dushyanth Sridhar (Tanglish/Tamil/Sanskrit), (2) Swami Sarvapriyananda (English/Advaita Sanskrit), (3) Hinglish podcast, (4) English tech talk | Keyterm recall ≥ 90% on Vedanta/Vaishnava packs with `sarvam:saaras:v4`; script switcher preserves Unicode cleanly; actual cost & latency logged to table |
| **Audio & Pacing QA** | Automated waveform & metadata checks on rendered M4A/MP4 | Minimum preserved breath ≥ `150 ms`; zero clipping/pop spikes at 15 ms crossfades; Car M4A loudness `-16.0 ± 1.0 LUFS`; `orig_ms ↔ paced_ms` seek drift `≤ 50 ms`; valid RSS 2.0/iTunes XML with HTTP 206 `Range` support |
| **Budget & Voice Gate Security** | Integration tests hitting `/api/voice/jobs/{id}/confirm` without preview, with expired/tampered token, or over budget | HTTP `403`/`409` rejected at both API and SQLite `CHECK` constraint; `cost_ledger` reconciles within ±1% |
| **Responsive UI & A11y** | Playwright across `1440×900`, `768×1024`, `390×844` + `impeccable detect` | Zero console/network errors; mobile touch targets ≥ 44 px; WCAG AA contrast; keyboard focus rings; `prefers-reduced-motion` honored; Devanagari & Tamil fonts render without tofu/clipping |
| **Extension Smoke Test** | Playwright Chromium with unpacked MV3 `apps/extension/dist` on YouTube & X | Side panel loads, captures captions, engages live $0 VAD pacing without breaking video controls, `"Open in Studio ↗"` deep-links cleanly |
| **Code Review & Live Prod** | `cr-review --deep --agent` per milestone + live `https://kural.pragnyalabs.com` check | Zero unresolved blockers; public `/` loads fast with Umami `/u/p.js` 200 OK; `/app` enforces auth; Tailscale daemon pairs & executes live job |

### 10.4 Key Technical Risks to Verify Early (Pre-M1/M2 Spikes)

1. **`Sarvam saaras:v4` Timestamp Granularity:** Run a 5-minute spike on real Dushyanth Sridhar & Swami Sarvapriyananda clips before M1 lock to confirm whether `saaras:v4` Batch API emits `word`-level or `chunk`-level timestamps in `codemix` mode, calibrating the Tier C forced-alignment fallback early.
2. **YouTube / X WebAudio CORS & AudioWorklet Behavior in Comet/Chrome MV3:** Verify `MediaElementAudioSourceNode` + `onnxruntime-web` WASM execution inside YouTube and X's strict CSP pages early; confirm whether an offscreen document or page-world bridge is needed and validate the Timeline Map fallback.
3. **OpenAI *Sign in with ChatGPT* (SIWC) PKCE Registration:** Verify exact OAuth client setup, redirect URI rules (`http://127.0.0.1:<port>/callback` vs self-hosted HTTPS), and refresh token handling for open-source local apps before coding the auth UI.
4. **`signalsmith-stretch` vs. `sonic` on Background Tambura/Music:** A/B test both engines at `1.25x–1.60x` on spiritual discourses with background tanpura/bhajans to set the best default `stretch_engine` per channel preset.
5. **Hetzner CX33 Shared Headroom & Cloudflare SSE Keepalive:** Measure real RSS memory footprint of `kural_api` + SQLite WAL + 1 concurrent audio-only FFmpeg render on CX33 (`MemoryMax=1536M`) and verify Cloudflare proxy preserves SSE streams past 100 s with 15 s heartbeat comments.
6. **`Kapture V3` & `Shruti` Accuracy on Tanglish/Sanskrit:** Benchmark both on our real fixture set before exposing `kapture-v3` as a default cloud fallback or recommending `shruti` beyond offline drafts.
7. **`MuseTalk 1.5` Serverless Cold Start & Talking-Head Skip Ratio:** Prototype the Modal L4 container + `YuNet`/`MediaPipe` face-segment filter on a 3-minute lecture clip to measure real cold-start time, GPU seconds/min, and visual lip-sync quality before M3.
8. **macOS 26 `FoundationModels` Indic Code-Mix & Context Limits:** Test `SystemLanguageModel` via a minimal Swift CLI on M4 Pro to confirm context window limits and Tamil/Sanskrit handling, verifying when to auto-route to `mlx-lm` or `Ollama`.
