# Lucid v2 — Greenfield Design Plan

**Version:** 4 (Phase 0 approved — `B · Midnight Cine` Dark/Light + Fish Audio & Sarvam primary) · **Date:** 2026-12-28 · **Status:** Approved — entering Phase 1  
**Repository:** `sreenivasanac/lucid` (MIT, public; v1 preserved at git tag `v1-archive` / `5b28038`)  
**Target & Phase 1 Staging Domain:** `https://lucid.pragnyalabs.com` (`127.0.0.1:8085`; live v1 at `https://kural.pragnyalabs.com` on `127.0.0.1:8080` stays untouched until Phase 1 passes owner review & CodeRabbit Verify and owner approves cutover)

---

## 1. Requirements & Functional Verification Plan

Every `MUST` requirement blocks phase completion and names a **real entry point** (never a mock or in-memory double) plus its concrete **proof artifact**. Requirement IDs stay fixed across plan revisions.

### Phase 1 — Greenfield Foundation, Showcase Landing & Core Ingestion Studio (`R1`–`R10`, `R24`)
- **R1 (`MUST`)** — Greenfield rewrite keeping `v1-archive` (`5b28038`) intact, archiving stale v1 `DESIGN.md` / `.impeccable/design.json` / old surface brief (not deleting history), and leaving live v1 (`kural.pragnyalabs.com`, port `8080`, `kural-video-studio.service`) untouched.
- **R2 (`MUST`)** — Pre-login homepage (`/`) with plain-English 3-second explanation (zero dev jargon), **real embedded public YouTube player** (`R3No-fFeiKs`, `kRVveygyTfw`, `zjkBMFhNj_g` switcher), clickable `Watch on YouTube ↗` link, interactive showcase (Insights, Timestamped Summary, Top Comments, 4-script Transcript, Natural Pace A/B, and clearly labeled AI-converted Accent Dub sample without GPU lip-sync), and honest CTAs (`Sign in to paste any URL` leading to `/login` with `"invite-only, or self-host"` note; `Extension coming soon` / install instructions until Phase 3 Chrome Web Store vs unpacked release).
- **R3 (`MUST`)** — Auth & security: Argon2id password login with rate limiting + WebAuthn passkeys (exact RP ID `lucid.pragnyalabs.com`, exact HTTPS origin, single-use expiring challenges) + scoped/expiring/revocable PATs + `Secure` host-only `HttpOnly` `SameSite=Lax` cookies + CSRF protection on mutations + separate `LUCID_SESSION_SECRET` and versioned `LUCID_VAULT_KEY` (AES-256-GCM only) + `Cache-Control: no-transform` on HTML responses.
- **R4 (`MUST`)** — Signed-in Studio (`/app`, `/app/v/:id?tab=insights|summary|comments|transcript`): prominent **"Paste any YouTube or X URL"** bar, real player (YouTube iframe with `referrerpolicy` for YouTube; **fetched media in Lucid `<video>` for X** with embed fallback + plain-text timestamps if fetch fails) + clickable source link, URL-synced active tab/video/filters, and clean drawers/routes for Car Listen, Batch Queue/Presets, and Settings.
- **R5 (`MUST`)** — Real ingestion pipeline (Phase 1 Step 0 validates Hetzner fetch **first**):
  - **YouTube:** oEmbed + YouTube Data API v3 (`videos.list`, `commentThreads.list`; 30-day TTL refresh/prune job) + Gemini native YouTube URL (public videos only, clipped/agentic windows for long talks, free tier `8 hr/day`, `~100 tok/s` static) + `$0/mo` Hetzner localhost Cloudflare WARP SOCKS5 (`127.0.0.1:40000`, **fail-closed proxy-mode installer with 5-min auto-disconnect rollback**) + isolated unprivileged native Deno `bgutil-ytdlp-pot-provider 2.0.2` (`127.0.0.1:4416`, fixes `GHSA-qpv9-8xfj-xx9m` fixed in `2.0.0`) + Deno JS runtime for unauthenticated `yt-dlp` (`--ignore-config --no-cookies --no-cookies-from-browser`, sanitized env, zero personal or anonymous cookies sent over WARP) + optional `LUCID_YTDLP_PROXY_URL` slot.
  - **X/Twitter:** Direct `yt-dlp` fetch (with optional fallback proxy) into Lucid `<video>`; handle deleted, protected, multi-video, and non-video posts cleanly; show `"Comments aren't available for X videos"`.
  - **Resumable Direct Upload Fallback:** `POST /api/uploads/init`, `PUT /api/uploads/{id}/chunk/{n}` (`<= 20 MB` chunks under Cloudflare `100 MB` cap), `POST /api/uploads/{id}/complete` with server-generated filenames, isolated staging, `ffprobe`/magic MIME validation, duration/resolution caps, SHA-256 checksum, disk reservation (`>= 2 GB` free floor), expiry & cleanup.
  - **Zero Surprise Spend:** Estimate shown before any paid ingest exceeding `LUCID_CONFIRM_COST_THRESHOLD_USD` (`$0.25`) and enforced against `LUCID_MONTHLY_COST_CAP_USD` (`$15.00`).
- **R6 (`MUST`)** — **Single-pass** Indic code-mix ASR (`Sarvam saaras:v4` `codemix` REST `<= 30 s` / 5-step Batch `> 30 s` with channel keyterms) + Gemini captionless transcript fallback (timestamps clearly labeled approximate). Other scripts (`Native`, `Translit`, `English`) are derived **lazily via cheap LLM text conversion** on tab open — never paying Sarvam multiple times. Hide script switcher on non-Indic videos. In-transcript search + clickable timestamped paragraphs.
- **R7 (`MUST`)** — Eightify-grade 4-tab companion (`packages/companion-ui` shared with Extension):
  - **Segmented 4-icon bar** with active pill + hover/focus tooltips (`Insights`, `Timestamped Summary`, `Top Comments`, `Transcript`) + copy, share, and tune icons at right. Pace & Dub live as **actions under the player**, not extra tabs crowding the 4-tab bar.
  - **Insights:** working `Insightful`/`Actionable`/`Study`, `List`/`Prose`/`Q&A`, `Detailed`/`Concise` dropdowns + grouped headings + `2–4` inline highlighted key phrases per bullet (returned as structured spans, no emoji chrome, at most one muted Lucide icon per row).
  - **Timestamped Summary:** bold TL;DR lead + clickable blue timestamps (`seekTo` landing within `<= 1.5 s` on YouTube iframe and Lucid `<video>`, plain-text fallback on non-seekable embeds).
  - **Top Comments:** muted `TLDR` prefix on AI viewer consensus + real YouTube comments with author, avatar, and like count (hidden/explained cleanly when comments are disabled, empty, or X source).
- **R8 (`MUST`)** — Inline model picker + strictly ToS-safe BYOK encrypted credential store (`Gemini`, `OpenAI`, `Anthropic`, `Sarvam`, `ElevenLabs`) + deployment-aware local/subscription router gated by `LUCID_DEPLOYMENT_MODE=hosted|local` (`/api/settings/models` returns `{ available, reason }`):
  - **Hosted (`lucid.pragnyalabs.com`):** BYOK yes; `Ollama`/`LM Studio` only via admin-allowlisted private/Tailscale URL (zero shell interpolation, SSRF-blocked arbitrary `localhost`); `claude` CLI **disabled**; `Sign in with ChatGPT` **disabled** until OpenAI approves remotely hosted integration and grants inference scopes.
  - **Local self-host:** All BYOK + `Ollama`/`LM Studio` + unmodified local `claude` CLI + official `Sign in with ChatGPT` (dynamic client registration; no static client ID required). Zero Antigravity OAuth wrapping.
- **R9 (`SHOULD`)** — Grounded transcript Q&A with clickable timestamp citations (`[mm:ss]` seeks active player).
- **R10 (`MUST`)** — Phase 1 Gate: `cr-review --deep --agent`, CodeRabbit Verify run on `sreenivasanac/lucid`, real browser proof pack (including `R24` accessibility), and Sreenivasan's explicit approval before Phase 2 starts.

### Phase 2 — Natural Faster Video, Car M4A, Private RSS, Settings & Car Listen (`R11`–`R16`, `R23`, `R24`)
- **R11 (`MUST`)** — Honest **Live Natural Pace** capability per surface (never promise WebAudio reading across a cross-origin YouTube iframe):

  | Surface | What Actually Works | UI Wording |
  | --- | --- | --- |
  | YouTube iframe in Studio | `getAvailablePlaybackRates()` rates + `seekTo` skipping long pauses (`>= 1.5 s`, tuned in spike) once a word-timing or VAD map exists | `"Skips long pauses"` (before map: `"Analyze to enable"`) |
  | Direct `<video>` (upload, cached media, fetched X) | Full live pitch-preserving speed ramp across silence gaps using precomputed VAD map | `"Natural Pace"` |
  | Extension on `youtube.com` / `x.com` (Phase 3) | Full control over the page's own `<video>` element, reacting right after silence starts | `"Natural Pace"` |
  | X embed fallback | None (blockquote embed has no seek/rate API) | Offer cached file or `"Render Faster MP4"` |
  | Rendered Faster MP4 | Exact silence cuts and any target speed | `"Render Faster MP4"` |

- **R12 (`MUST`)** — One-click **"Render Faster MP4"** inside isolated `lucid-worker.service` (`MemoryMax=1280M`, `MAX_CONCURRENT_FFMPEG_RENDERS=1`): defaults to 720p, **chunked renders for long `>= 2 hr` lectures**, disk-space reservation before accepting, ETA readout, FFmpeg executable capability probe (`-/filter_complex` on macOS FFmpeg `9.1` vs `-filter_complex_script` on Hetzner FFmpeg `6.1.1`), per-chunk timeline alignment (not just end-duration rescaling!) measuring decoded A/V + transcript marker drift `<= 20 ms` at interior & end checkpoints, Original vs Faster A/B player, and HTTP `206` byte-range streaming.
- **R13 (`MUST`)** — Two-pass **`-16.0 ± 1.0 LUFS` Car M4A** export (64 kbps AAC-LC, pass-one `loudnorm=print_format=json` values fed into pass two on the identical paced timeline, true peak `<= -1.0 dBTP`, embedded chapter markers) + **Private Podcast RSS** unified strictly at `/rss/{token}.xml` and `/rss/{token}/media/{artifact_id}.m4a` (no session cookies needed by podcast apps; encrypted token for copy + SHA-256 hash for lookup; nginx `location ^~ /rss/ { access_log off; }`; rotation revokes both feed and enclosure URLs; active feed episodes pinned from LRU eviction or pruned from XML on eviction).
- **R14 (`MUST`)** — Dedicated mobile **Car Listen** mode (`/app/car`) with `>= 48 px` touch targets (`-15 s`, Play/Pause, `+30 s`, speed toggle, Original/Dub toggle), Media Session API lock-screen controls, live synchronized transcript line, and offline PWA audio cache.
- **R15 (`SHOULD`)** — Layer-1 one-tap presets (`Quick Summary`, `Vedanta / Tamil Discourse`, `Natural Fast 1.35x`, `Car Audio`) + Layer-2 per-video contextual drawer (`videos.overrides_json`: pause floor `0.15–0.50 s`, breath padding, base speed, silence speed, chapter range).
- **R23 (`MUST`)** — Layer-3 **Settings & Module Hub** (`/app/settings`): `user_settings` table + `videos.overrides_json` with explicit precedence (**video override → channel preset → global default**), custom summary prompt templates, cost caps (`confirm_threshold`, `per_job_cap`, `monthly_cap`), and per-device module visibility toggles (`localStorage` per browser + synced defaults).
- **R16 (`MUST`)** — Phase 2 Gate: `cr-review --deep --agent`, CodeRabbit Verify run, real media proof pack (including `R24` accessibility), and Sreenivasan's explicit approval before Phase 3 starts.

### Phase 3 — Audio-Track Accent Dubbing, Batch Queue, Chrome Extension & Live Deploy (`R17`–`R22`, `R24`)
- **R17 (`MUST`)** — Audio-track **Accent Dubbing & Natural Re-Voicing** synced onto the video (real provider audio only — **never** robotic browser `window.speechSynthesis`!; **explicitly NO GPU lip-sync / Modal toggle**):
  - **Primary Owner-Selected Voice Providers (locked 2026-12-28, both keys ready in `.env`):**
    1. **Fish Audio `s3-pro`** (`$15/1M UTF-8 bytes ≈ $0.77–$0.87/hr`, `s3-pro-free` `$0` smoke, 2M+ voices, 10 s instant cloning, 68 langs, `[bracket]` emotion/pacing tags; clearly labeled **"AI voice"** when re-voicing).
    2. **Sarvam AI** (`bulbul:v4-flash` `200+` personas `₹2/1k chars ≈ $1.40/hr`, `bulbul:v3` `37` CER-rated Indian voices: `mani`, `priya`, `ishita`, `ratan`, `shubh`, `ashutosh`, `anand`, `kabir`; and **Sarvam Dubbing API** `POST /dubbing/jobs`, `editor_flow: false`, `₹40/min`, voice-cloned Indic translation).
  - **Optional BYOK Provider Slots (not primary defaults):** ElevenLabs Voice Changer v2 (`eleven_voice_changer_v2`, `$0.12/min`, `<= 4.5 min` chunks, built-in **Infinity voices** replacing retiring `George` expiring Dec 31, 2026) + `eleven_v4`/`eleven_v4_turbo`, Gemini `3.8-flash-tts`/`3.8-flash-lite-tts` (`GET /v1beta/voices` 2,000+ accent library), and Cartesia Sonic 3.6 (`~$2.20–$3.00/hr`, 44 langs).
- **R18 (`MUST`)** — Mandatory **backend-enforced, atomic real preview + explicit dollar cost confirmation gate** + per-job (`$5.00` default — ~41 min ElevenLabs VC v2; `1 hr` = `$7.20`, `2 hr` = `$14.40`) & monthly (`$15.00`) caps in **integer micro-USD**:
  - Button discloses **real provider preview price** upfront (`$0.00` on Fish `s3-pro-free`, `~$0.01` on Gemini/Fish/Sarvam, `~$0.06` on 30 s ElevenLabs VC v2).
  - Over-cap full talks display an explicit `"Over your $5.00 job cap — select chapters, switch to a lower-cost voice (Fish/Gemini/Sarvam), or raise cap"` state.
  - `dub_previews` binds `(user_id, video_id, source_sha256, provider, model_id, voice_id, canonical_settings_hash, preview_artifact_id, estimated_micro_usd, expires_at)`.
  - `POST /api/videos/{id}/dub/render` atomically consumes inside one SQLite `BEGIN IMMEDIATE` transaction (`UPDATE dub_previews SET consumed_at=? WHERE id=? AND user_id=? AND consumed_at IS NULL AND expires_at > ?`), verifies `confirmed_max_micro_usd >= live_estimated_micro_usd`, creates exactly one idempotent `jobs` row, enforces cumulative chunk spend limits, and records partial-failure charges. Replays, concurrent double-clicks, expired, or altered settings return HTTP `409`.
- **R19 (`MUST`)** — Playlist / Channel **Batch Queue** (with mandatory **batch total cost confirmation** before queuing paid ingests, concurrency `1`, pause/cancel/retry, SSE updates) + Saved **Channel Presets** & custom keyterm glossaries (`VAISHNAVA_TAMIL_TERMS`, `ADVAITA_VEDANTA_TERMS` with native-script aliases).
- **R20 (`MUST`)** — Responsive **`320–500 px`** Chrome / Comet MV3 Extension (`apps/extension`, reusing `packages/companion-ui`): side panel beside YouTube & X mirroring the 4-icon bar + `$0` live Natural Pace on the page `<video>` + `"Open in Lucid ↗"` + PAT pairing & explicit allowed origins + YouTube SPA navigation handling.
- **R21 (`MUST`)** — Live production deploy to **`https://lucid.pragnyalabs.com`** on Hetzner CX33 (`lucid-api.service` `127.0.0.1:8085` `MemoryMax=512M`, `lucid-worker.service` `MemoryMax=1280M`, isolated `bgutil-pot.service` `127.0.0.1:4416` `MemoryMax=384M`, `warp-svc` proxy-only `127.0.0.1:40000`, `4 GB` LRU cache with `2 GB` free floor, nginx + Umami + `/rss/` `access_log off` + `Cache-Control: no-transform`), leaving `kural.pragnyalabs.com` untouched until owner approves cutover.
- **R22 (`MUST`)** — Phase 3 Gate: `cr-review --deep --agent`, CodeRabbit Verify run, live production E2E verification (including `R24`), README/memory sync, and Sreenivasan's final approval.

### Cross-Phase Accessibility Requirement
- **R24 (`MUST`, every phase)** — WCAG AA accessibility verified per phase across **both Dark and Light modes**: automated `axe-core` pass (0 critical/serious violations), keyboard-only pass opening every menu/dialog/tab, `role="tablist"` with accessible labels on icon tabs, AA contrast check on inline highlights & blue timestamps in **both** themes, `lang="ta"`, `lang="hi"`, `lang="sa"` attributes on native-script runs, `200%` zoom without clipping, and `prefers-reduced-motion` support.

### Verification Matrix

| R# | Phase | Priority | Flow Kind | Real Entry Point | Proof Artifact | Pass Criterion |
| --- | --- | --- | --- | --- | --- | --- |
| R1 | P1 | MUST | Git/Infra | `git rev-parse v1-archive` & `curl -sI https://kural.pragnyalabs.com` | CLI output | Tag = `5b28038`; stale Kural design files archived; v1 returns `200` |
| R2 | P1 | MUST | Interactive UI | Browser `GET /` (unauthenticated) | `1440x900` & `390x844` PNGs + `<=20 s` MP4 + 2x3 sheet | Real YT iframe reaches **playing** state & `currentTime` advances (not Error 153); CTAs work; zero jargon; 0 console errors |
| R3 | P1 | MUST | Auth/Security | Login, WebAuthn passkey, PAT denial, cookie headers, rate limit | Pytest output + `curl -sI` dump | Argon2id ok, 401 unauth, PAT scope denial (`403`), CSRF block, `Secure`/`HttpOnly`/`no-transform` headers verified; secrets never echoed |
| R4 | P1 | MUST | Interactive UI | `/app` paste YT + X URLs → `/app/v/:id?tab=...` | `1440x900` & `390x844` PNGs + `<=20 s` MP4 + 2x3 sheet | Real YT iframe & fetched X `<video>` + clickable source link; reload restores URL tab/filters |
| R5 | P1 Step 0 + P1 | MUST | External API + CLI | Hetzner WARP/`bgutil` 10-video stress test (`>=2 hr` talk) + `POST /api/videos/ingest` (public YT, unlisted/restricted fallback, X, resumable upload) | Trace/binding check + 10-video log + `<$0.05` smokes + interrupted/malformed/low-disk upload tests | `warp=on`, loopback-only IPv4/IPv6, zero cookies, `>=8/10` incl. `>=2 hr` download (else fallback documented); resumable upload validates & cleans staging |
| R6 | P1 | MUST | External API + UI | `POST /api/videos/{id}/transcribe` (`R3No-fFeiKs` 25 s REST + `>30 s` Batch) + lazy script tabs | Live smoke JSON (`~$0.006`) + PNGs of all 4 scripts + non-Indic video PNG | 0 null words; single paid ASR pass; all 4 scripts render Unicode cleanly; switcher hidden on English-only |
| R7 | P1 | MUST | Interactive UI | Dropdowns, blue timestamp click (YT + X), Comments tab, restricted-source UI states | `<=20 s` MP4 + 2x3 sheet + JSON snippet | 4-icon bar + tooltips + structured highlights; click seeks player within `<= 1.5 s`; real YT comments + `TLDR`; X shows comments-unavailable note |
| R8 | P1 | MUST | Security + UI | Settings BYOK save + real hosted vs local provider invocation | Pytest AES-GCM roundtrip + `/api/settings/models` JSON + real LLM call log | Hosted disables `claude` CLI/arbitrary localhost; secrets encrypted with `LUCID_VAULT_KEY` & never echoed; real call succeeds |
| R9 | P1 | SHOULD | API + UI | `POST /api/videos/{id}/ask` | JSON + seek clip | Cites real `[mm:ss]` timestamp from stored transcript |
| R10 | P1 | MUST | Review Gate | `cr-review --deep --agent` + `coderabbit verify` + owner | Review summary + Verify report + approval note | Zero unresolved Critical/Major; Verify passes; owner approves |
| R11 | P2 | MUST | Interactive Media | Gap skipping on each row of surface matrix | Measured rate/seek log + `<=20 s` MP4 per available surface | YouTube iframe skips `>=1.5 s` pauses post-analysis; direct `<video>` ramps smoothly; X embed shows fallback wording |
| R12 | P2 | MUST | Audio/Video Render | `POST /api/videos/{id}/pace/render` (short + `>=2 hr` 720p chunked) | Real `.mp4` + `ffprobe` + decoded interior/end A/V & transcript offset measurements + HTTP `206` headers | Valid H.264/AAC MP4; interior & end drift `<= 20 ms`; `206`, `Content-Range`, suffix range, `416`, `HEAD` pass |
| R13 | P2 | MUST | Audio + RSS | Car M4A render + cookie-less `/rss/{token}.xml` & enclosure fetch + podcast app | Real `.m4a` + `loudnorm=print_format=json` output + `ffprobe` + curl `206` through Cloudflare + podcast app screenshot | `-16.0 ± 1.0 LUFS`, TP `<= -1.0 dBTP`, chapters accurate, cookie-less `206` works, rotation returns `404` on feed & enclosure |
| R14 | P2 | MUST | Mobile UI | Real phone `/app/car` + airplane-mode reload | `390x844` PNG + phone lock-screen photo/video + DOM target check | Controls `>= 48 px`, Media Session works, offline cached audio plays after reload |
| R15 | P2 | SHOULD | Interactive UI | Layer-1 preset + Layer-2 drawer slider override | PNG + persisted `overrides_json` diff | Reload keeps override without mutating global defaults |
| R23 | P2 | MUST | Interactive UI | `/app/settings` module toggle + prompt template + precedence test | Pytest precedence matrix + desktop/mobile PNG | Video → channel preset → global precedence holds; per-device modules persist |
| R16 | P2 | MUST | Review Gate | `cr-review --deep --agent` + `coderabbit verify` + owner | Review summary + Verify report + approval note | Zero unresolved Critical/Major; Verify passes; owner approves |
| R17 | P3 | MUST | External API + Media | Real previews & chunked renders across approved voice providers (`ElevenLabs VC v2` Infinity voice 15 s smoke `~$0.03`, `Fish s3-pro-free` `$0`, `Gemini 3.8-flash-tts`, `Sarvam bulbul:v4-flash/v3` + `Sarvam Dub`) | Real `.mp3`/`.mp4` + `ffprobe` + interior seam/drift report + UI PNG | Real provider audio (never `speechSynthesis`); chunk seams `<= 20 ms` drift; TTS labeled "AI voice"; Infinity IDs (no retiring George); zero lip-sync strings/code |
| R18 | P3 | MUST | Security/Cost Gate | Concurrent double-confirm, replay, expired, altered-settings, over-cap tests | Pytest concurrency output + live `409` → `200` curl + UI PNG | Exactly 1 paid job created on concurrent confirm; cap blocks `$7.20` 1-hr dub under `$5` default |
| R19 | P3 | MUST | Async Queue + UI | 2-video playlist with channel preset + batch confirmation + pause/cancel/retry | SSE log + `/app/queue` PNG + persisted glossary JSON | Batch total confirmed before run; sequential (`1`); restart recovery works |
| R20 | P3 | MUST | Browser Extension | Unpacked `apps/extension/dist` in **Chrome AND Comet** on YouTube (SPA nav) & X | `1440x900` PNGs (both browsers, `320–500 px` width) + PAT pairing check | 4-icon bar + Live Pace on page `<video>` + `"Open in Lucid ↗"` work; 0 errors |
| R21 | P3 | MUST | Live Production | `https://lucid.pragnyalabs.com` + Hetzner health + restart recovery + range via Cloudflare | `curl -sI`, WARP `trace`, `bgutil /ping`, `ss -tlnp`, live media playback PNG, `systemctl status` | `200 OK`, TLS valid, loopback-only bindings, worker isolated, `kural` untouched |
| R22 | P3 | MUST | Review Gate | `cr-review --deep --agent` + `coderabbit verify` + owner | Final report + Verify report + updated `knowledge.md` | Zero unresolved Critical/Major; Verify passes; owner approves |
| R24 | P1–P3 | MUST | Accessibility | axe-core + keyboard-only pass + `200%` zoom + Tamil/Devanagari `lang` check (Dark & Light) | axe JSON + focus-ring PNGs (both themes) | 0 critical/serious axe violations; full keyboard flow; AA contrast in both Dark and Light modes |

---

## 2. External Access, API Keys & Software Required

All 6 third-party API keys are **already stored** in `/Users/sreenivasanac/SoftwareProjects/lucid/.env` (`chmod 600`; key names only, never print values).

| Item | Kind | Status Today | Needed For | Notes |
| --- | --- | --- | --- | --- |
| `SARVAM_API_KEY` | `env` | Ready in `.env` | P1–P3 test/deploy | `saaras:v4` single-pass `codemix` ASR + `bulbul:v3` AI-voice dub |
| `GEMINI_API_KEY` | `env` | Ready in `.env` | P1–P3 test/deploy | Native YouTube URL (public only, 8 hr/day free tier), Insights/Summary/TL;DR, lazy script conversion |
| `YOUTUBE_API_KEY` | `env` | Ready in `.env` | P1 test/deploy | YouTube Data API v3 (`10k` units/day free; rotate by `2027-03-28`; 30-day cache TTL) |
| `OPENAI_API_KEY` | `env` | Ready in `.env` | P1 BYOK/test | Project-scoped service account (rotate by `2027-03-28`) |
| `ANTHROPIC_API_KEY` | `env` | Ready in `.env` | P1 BYOK/test | Optional Claude summarization/Q&A |
| `ELEVENLABS_API_KEY` | `env` | Ready in `.env` (valid on `/v1/models`; lacks `voices_read`) | P3 test/deploy | Voice Changer v2 (`$0.12/min`, 5-min chunks) & Eleven v4/v4 Turbo with built-in **Infinity voices** (replaces retiring `George`) |
| `FISH_API_KEY` | `env` | **Ready in `.env`** (filed from locker 2026-12-28) | P3 primary | Fish Audio `s3-pro` (`~$0.77–$0.87/hr`, `s3-pro-free` `$0` smoke, 2M+ voices, 10 s cloning) |
| `CARTESIA_API_KEY` | `env` | Optional empty BYOK slot | Optional P3 | Cartesia Sonic 3.6 (`~$2.20–$3.00/hr`, #1 Voice Arena conversational model) |
| `LUCID_SESSION_SECRET` | `env` | Generate at deploy | P1 build / P3 deploy | 32+ byte CSPRNG hex for session/CSRF signing (separate from vault key!) |
| `LUCID_VAULT_KEY` | `env` | Generate at deploy | P1 build / P3 deploy | Versioned 32-byte AES-256-GCM key (`LUCID_VAULT_KEYS_JSON` supports rotation/re-encryption) |
| `LUCID_ADMIN_EMAIL` / `LUCID_ADMIN_PASSWORD_HASH` | `env` | Owner sets at deploy | P1 staging / P3 deploy | Argon2id hash of admin passphrase (`12+ chars`) |
| `LUCID_DEPLOYMENT_MODE` | `env` | Set per env | P1–P3 | `hosted` on Hetzner (`lucid.pragnyalabs.com`); `local` for self-host |
| `LUCID_UMAMI_WEBSITE_ID` | `env` | Create in Umami at P3 | P3 deploy | First-party `/u/p.js` analytics on `lucid.pragnyalabs.com` |
| `LUCID_YTDLP_PROXY_URL` | `env` | Optional empty slot | Optional fallback | Paid ISP proxy URL if WARP fails Step 0 stress test or throttles |
| `LUCID_OLLAMA_ALLOWLIST` | `env` | Optional empty slot | Optional hosted | Admin-configured private/Tailscale Ollama base URLs on hosted deployments |
| `ffmpeg`, `ffprobe`, `yt-dlp`, `deno`, `uv`, `node`, `pnpm` | `binary` | Ready on Mac | P1–P3 build/test | Local: FFmpeg `9.1`, `yt-dlp 2026.12.12`, Deno `2.9.10`, Node `24.18.0`, pnpm `12.18.0`, uv `0.6.12` |
| `cloudflare-warp`, `deno`, `bgutil-ytdlp-pot-provider 2.0.2` | `binary`/`service` | **Phase 1 Step 0** (owner OK first!) | P1 Step 0 / P3 deploy | Localhost only: WARP SOCKS5 `127.0.0.1:40000`, isolated `bgutil` `127.0.0.1:4416` |
| `coderabbit` CLI + Verify | `cli_auth` | Ready & enrolled | P1–P3 gates | `sreenivasanac/lucid` same numeric repo ID; Carrots approved 2026-12-28 |

Not needed for v2: Modal GPU tokens (GPU lip-sync excluded), Supadata API, static `OPENAI_SIWC_CLIENT_ID` for local open-source SIWC (uses dynamic registration), mandatory MacBook background daemon.

```json
[
  {"name": "Sarvam API", "kind": "env", "envVar": "SARVAM_API_KEY", "binary": null, "cli": null, "whereToGet": "Already in .env", "provisioner": "user_locker", "requiredFor": "test"},
  {"name": "Gemini API", "kind": "env", "envVar": "GEMINI_API_KEY", "binary": null, "cli": null, "whereToGet": "Already in .env", "provisioner": "user_locker", "requiredFor": "test"},
  {"name": "YouTube Data API v3", "kind": "env", "envVar": "YOUTUBE_API_KEY", "binary": null, "cli": null, "whereToGet": "Already in .env (GCP gen-lang-client-0898600528)", "provisioner": "user_locker", "requiredFor": "test"},
  {"name": "OpenAI API", "kind": "env", "envVar": "OPENAI_API_KEY", "binary": null, "cli": null, "whereToGet": "Already in .env", "provisioner": "user_locker", "requiredFor": "optional"},
  {"name": "Anthropic API", "kind": "env", "envVar": "ANTHROPIC_API_KEY", "binary": null, "cli": null, "whereToGet": "Already in .env", "provisioner": "user_locker", "requiredFor": "optional"},
  {"name": "ElevenLabs API", "kind": "env", "envVar": "ELEVENLABS_API_KEY", "binary": null, "cli": null, "whereToGet": "Already in .env (built-in Infinity catalog fallback; lacks voices_read)", "provisioner": "user_locker", "requiredFor": "test"},
  {"name": "Fish Audio API", "kind": "env", "envVar": "FISH_API_KEY", "binary": null, "cli": null, "whereToGet": "Already in .env (filed from ~/.locker/keys.txt 2026-12-28)", "provisioner": "user_locker", "requiredFor": "test"},
  {"name": "Cartesia API", "kind": "env", "envVar": "CARTESIA_API_KEY", "binary": null, "cli": null, "whereToGet": "Optional BYOK slot (play.cartesia.ai)", "provisioner": "user_locker", "requiredFor": "optional"},
  {"name": "Lucid Session Secret", "kind": "env", "envVar": "LUCID_SESSION_SECRET", "binary": null, "cli": null, "whereToGet": "openssl rand -hex 32", "provisioner": "auto_cli", "requiredFor": "deploy"},
  {"name": "Lucid Vault Key (AES-256-GCM)", "kind": "env", "envVar": "LUCID_VAULT_KEY", "binary": null, "cli": null, "whereToGet": "openssl rand -base64 32 (separate from session secret)", "provisioner": "auto_cli", "requiredFor": "deploy"},
  {"name": "Admin Password Hash (12+ chars)", "kind": "env", "envVar": "LUCID_ADMIN_PASSWORD_HASH", "binary": null, "cli": null, "whereToGet": "Owner supplies 12+ char passphrase hashed via argon2id CLI", "provisioner": "user_locker", "requiredFor": "deploy"},
  {"name": "Optional Paid Proxy URL", "kind": "env", "envVar": "LUCID_YTDLP_PROXY_URL", "binary": null, "cli": null, "whereToGet": "Leave empty unless WARP fails Step 0 stress test", "provisioner": "user_locker", "requiredFor": "optional"},
  {"name": "FFmpeg & FFprobe", "kind": "binary", "envVar": null, "binary": "ffmpeg", "cli": null, "whereToGet": "Homebrew (local 9.1) / apt (Hetzner 6.1.1)", "provisioner": "auto_cli", "requiredFor": "build"},
  {"name": "Deno runtime (Hetzner)", "kind": "binary", "envVar": null, "binary": "deno", "cli": null, "whereToGet": "Official Deno binary installed in Phase 1 Step 0", "provisioner": "auto_cli", "requiredFor": "test"},
  {"name": "Cloudflare WARP proxy-mode (Hetzner)", "kind": "service", "envVar": null, "binary": "warp-cli", "cli": "warp-cli", "whereToGet": "pkg.cloudflareclient.com APT repo — owner confirms before install; fail-closed proxy mode + rollback timer", "provisioner": "auto_cli", "requiredFor": "test"},
  {"name": "bgutil PO Token HTTP server (Hetzner)", "kind": "service", "envVar": null, "binary": null, "cli": "deno", "whereToGet": "Brainicism/bgutil-ytdlp-pot-provider v2.0.2 isolated unprivileged systemd on 127.0.0.1:4416", "provisioner": "auto_cli", "requiredFor": "test"},
  {"name": "CodeRabbit Verify", "kind": "cli_auth", "envVar": null, "binary": "coderabbit", "cli": "coderabbit", "whereToGet": "Already authenticated & enrolled on sreenivasanac/lucid", "provisioner": "auto_cli", "requiredFor": "test"}
]
```

---

## 3. Approach, Scope & Versions Checked

### Key Design Decisions
- **Greenfield `lucid_*` rewrite inside `sreenivasanac/lucid` (`v1-archive` preserved):** Eliminates v1 placeholder players, fake demo ingest, and unused GPU lip-sync/daemon complexity. *Rejected:* incremental patch on `kural_*`.
- **Shared `packages/companion-ui` + split `lucid-api` / `lucid-worker` services:** Web and Extension share the exact Eightify 4-tab components so they never drift. Splitting FFmpeg into `lucid-worker.service` (`MemoryMax=1280M`) ensures a heavy render OOM never crashes `lucid-api.service` (`MemoryMax=512M`). *Rejected:* duplicated UI or running FFmpeg inside the API process.
- **SQLite WAL on Hetzner CX33:** Zero extra daemon RAM on a shared 8 GB VPS, `BEGIN IMMEDIATE` atomic preview-gate transactions, clean Alembic migrations. *Rejected:* dedicated Postgres container.
- **Phase 1 Step 0 fail-closed WARP + isolated native Deno `bgutil-pot.service` (`v2.0.2`):** Proves Hetzner download reliability before building Phase 1 against it. Pins `2.0.2` (`GHSA-qpv9-8xfj-xx9m` fixed in `2.0.0`). *Rejected:* waiting until Phase 3 to test WARP's 10 s local proxy request limit / UDP-HTTP3 behavior, or using Docker bridge without `--net=host`.
- **Single paid ASR pass + lazy script derivation:** Runs Sarvam `saaras:v4` `codemix` once per video; generates `Native`, `Translit`, and `English` on demand from the stored transcript via cheap LLM text conversion. *Rejected:* running separate paid Sarvam passes per script mode.
- **Gemini 3.x / Helium over deprecated 2.5:** `gemini-2.5-flash` / `pro` deprecated Nov 2, 2026 (auto-routed Dec 1). Uses `gemini-3.5-flash-lite`, `gemini-3.8-flash`, or `gemini-helium` in clipped/agentic windows for long talks.
- **Runtime FFmpeg capability probe & chunked per-segment timeline alignment:** Probes `-/filter_complex` (FFmpeg `9.1`) vs `-filter_complex_script` (Hetzner `6.1.1`) via executable smoke test; aligns video/audio durations per chunk instead of rescaling only end-duration transcript anchors.
- **Integer micro-USD for all pricing & caps:** Eliminates floating-point rounding drift in cost gates and cumulative chunk accounting.
- **Keep TypeScript `^5.8.3` in Phase 1:** Registry latest is `7.1.2`, while Vite/Vitest/shadcn ecosystems are stabilizing around TS 5.x/6.x.
- **Strict zero-personal-cookie rule over WARP:** Enforce `--ignore-config --no-cookies --no-cookies-from-browser` and sanitized subprocess env whenever routing through `127.0.0.1:40000`. (Explicitly blocks all cookies — personal and anonymous — over WARP unless the owner approves otherwise.)
- **Audio-track Accent Dub ONLY (no GPU lip-sync):** Cuts cost and removes Modal tokens/cold starts.

### Out of Scope for v2
- GPU lip-sync (`MuseTalk`, `HeyGen`, Modal tokens)
- Paid `Supadata` API dependency
- Mandatory MacBook background daemon over Tailscale
- Obsidian/Kosha one-click export (deferred past Phase 3)
- Multi-tenant billing / Stripe / public SaaS sign-ups (invite-only personal + MIT self-host)

### Checked Package & API Versions (2026-12-28)

| Layer | Package / API | Latest Checked (2026-12-28) | Planned Pin / Policy |
| --- | --- | --- | --- |
| Node / PM | `node` / `pnpm` | `24.18.0` / `12.18.0` | `>=22` / `pnpm@12.18.0` |
| Web UI | `react` / `react-router` | `19.3.1` / `8.5.5` | `^19.3.0` / `^7.6` or `^8.5` (verify compat in P1) |
| Bundler | `vite` / `vitest` | `8.4.6` / `5.1.2` | `^8.4.0` (else `^6.3.5` if plugin mismatch) |
| Styling / UI | `tailwindcss` / `@tailwindcss/vite` / `@base-ui/react` / `lucide-react` / `motion` / `sonner` | `4.3.5` / `4.3.5` / `1.10.0` / `1.96.0` / `15.0.3` / `2.0.8` | Latest stable minor; `shadcn/ui` on Base UI |
| TS | `typescript` | `7.1.2` (registry latest) | `^5.8.3` (ecosystem-safe) |
| Python | `python` / `uv` | `3.12` / `0.6.12` | `>=3.12` / `uv` |
| API / DB | `fastapi` / `uvicorn` / `sqlalchemy` / `aiosqlite` / `alembic` / `pydantic` / `httpx` | `0.170.1` / `0.58.0` / `2.1.10` / `0.22.1` / `1.20.1` / `2.14.4` / `0.29.0` | Latest compatible minor locked in `uv.lock` |
| Auth | `argon2-cffi` / `webauthn` / `cryptography` | `webauthn 3.1.0` | `argon2-cffi>=23.1`, `webauthn>=3.1`, AES-256-GCM |
| AI / Media | `google-genai` / `anthropic` / `openai` / `pysilero-vad` | `3.12.0` / `2.25.0` / `3.76.1` / `3.4.1` | Latest locked in `uv.lock` |
| Fetch / POT | `yt-dlp` / `bgutil-ytdlp-pot-provider` / `deno` | `2026.12.12` / `2.0.2` / `2.9.10` (local) | Pin `bgutil` `2.0.2` (`GHSA-qpv9-8xfj-xx9m` fixed in `2.0.0`) |
| FFmpeg | Local macOS / Hetzner Ubuntu 24.04 | `9.1` / `6.1.1` | Executable capability probe (`-/filter_complex` vs `-filter_complex_script`) |
| Gemini API | `gemini-3.5-flash-lite` / `gemini-3.8-flash` / `gemini-helium` | Active (2.5 deprecated Nov 2, 2026) | `3.5-flash-lite`: `$0.30/$2.50`/1M (`~$0.11/hr` static video); `3.8-flash`: `$0.75/$3.75` through Dec 31, 2026 (`$1.50/$7.50` Jan 1, 2027, `~$0.27→$0.54/hr` static); public YT URLs only, free tier `8 hr/day`, `1M` ctx `~3 hr` low-res |
| YouTube API | YouTube Data API v3 | Active | `10,000` units/day free; 30-day cache retention limit |
| Sarvam | `saaras:v4` / `bulbul:v4-flash` / `bulbul:v3` / Dub | Checked Dec 28, 2026 | ASR `~$0.31/hr`; `bulbul:v4-flash` `200+` personas `₹2/1k chars (~$1.40/hr)`; `bulbul:v3` `37` CER-rated voices `₹3/1k chars`; Dub `₹40/min` (`editor_flow: false`) |
| ElevenLabs | `eleven_voice_changer_v2` / `eleven_v4` / `eleven_v4_turbo` | Live `/v1/models` `200 OK` Dec 28, 2026 | VC v2 **`$0.12/min`**, **max 5 min/req**; `v4`/`v4_turbo` `$0.04–$0.08/1k chars`; **legacy Default voices incl. `George` retire Dec 31, 2026 → Infinity voices** |
| Gemini TTS | `gemini-3.8-flash-tts` / `gemini-3.8-flash-lite-tts` | Live `/v1beta/voices` & `/models` `200 OK` Dec 28, 2026 | 30 studio + 2,000+ Extended Voice Library (132 langs); `$0.81/hr` through Dec 31, 2026 → `$1.62/hr` Jan 1, 2027 |
| Fish Audio | `s3-pro` / `s3-pro-free` (`s1` retires Dec 31, 2026) | Docs checked Dec 28, 2026 | `$15/1M UTF-8 bytes (~$0.77–$0.87/hr)`; tied #1 Speech Arena, 95.8% #1 pronunciation accuracy, 68 langs, 2M+ voices, 10 s cloning; `s3-pro-free` `$0` dev tier |
| Cartesia | `sonic-3.6` (optional BYOK) | Docs checked Dec 28, 2026 | `~$0.037–$0.05/1k chars (~$2.20–$3.00/hr)`, 44 langs; OpenAI `tts-1`/`gpt-4o-mini-tts` **excluded (shut down Jan 6, 2027)** |
| Cloudflare | Proxy read timeout | `125 s` documented | Keep `100 s` conservative design budget (`25 s` SSE heartbeat) |

---

## 4. Technical Design & Must Not Break

### Repo Layout After Phase 1–3 Rewrite
```text
lucid/
├── PRODUCT.md
├── DESIGN.md                        # Fresh v2 system (v1 DESIGN.md archived in P1)
├── docs/
│   ├── DESIGN_PLAN.md
│   ├── design/prototypes/           # Phase 0 HTML prototypes
│   └── research/                    # Carried-forward spike measurements
├── apps/
│   ├── web/                         # React 19 + Vite + Tailwind 4 + shadcn/ui (Base UI) PWA
│   └── extension/                   # Responsive 320–500px Chrome/Comet MV3 side panel
├── packages/
│   ├── companion-ui/                # Shared Eightify 4-tab bar, Insights, Summary, Comments, Transcript
│   └── shared-types/                # OpenAPI-generated TS client & shared schemas
├── backend/
│   ├── pyproject.toml / uv.lock
│   ├── alembic/
│   ├── lucid_core/                  # Platform parsers, ingest router, isolated yt-dlp/WARP/bgutil, YT API v3, Sarvam, Gemini, deployment-aware LLM router, AES-GCM vault
│   ├── lucid_pacing/                # pysilero-vad planner, FFmpeg capability probe, chunked timeline aligner, MP4 & 2-pass -16 LUFS Car M4A
│   ├── lucid_voice/                 # Multi-provider voice router: ElevenLabs VC v2 (Infinity voices, <=4.5 min chunker) + v4/v4_turbo, Fish s3-pro, Gemini 3.8 TTS, Sarvam bulbul:v4-flash/v3 + Dub, optional Cartesia; atomic preview gate & micro-USD tracker (NO lip-sync)
│   ├── lucid_api/                   # FastAPI routes, auth/passkeys/PATs, uploads, durable jobs, /rss/{token}* routes, SSE heartbeat bus, SPA mount
│   ├── lucid_worker/                # Separate worker loop consuming SQLite jobs (1 FFmpeg at a time)
│   └── tests/                       # Unit + integration + concurrency + contract tests
└── deploy/
    ├── lucid-api.service            # systemd (127.0.0.1:8085, MemoryMax=512M)
    ├── lucid-worker.service         # systemd (MemoryMax=1280M, restart-safe job recovery)
    ├── bgutil-pot.service           # systemd unprivileged user, read-only code, 127.0.0.1:4416, MemoryMax=384M
    ├── setup-warp-proxy.sh          # Fail-closed proxy-mode-first installer with 5-min auto-disconnect rollback
    └── nginx-lucid.conf.example     # /u/ Umami, ^~ /rss/ access_log off, SSE buffering off, no-transform
```

### Platform-Specific Ingestion Architecture

```mermaid
flowchart TD
    U["User submits URL or Upload"] --> S{"Platform"}
    S -- "YouTube" --> YT1["oEmbed + Data API v3 (videos.list + commentThreads.list; 30d TTL)"]
    YT1 --> YT2{"Public & captions available?"}
    YT2 -- "Captionless & public" --> G["Gemini native YouTube URL (clipped/agentic window; <=8h/d free tier)"]
    YT2 -- "Unlisted / private / age-gated / removed" --> UF["Authorized direct upload or source-only error state"]
    YT2 -- "Need raw audio/video (Sarvam, Pace MP4, Car M4A, Dub)" --> W["Isolated unprivileged yt-dlp (--ignore-config --no-cookies --no-cookies-from-browser --http-chunk-size) via socks5h://127.0.0.1:40000 + bgutil 127.0.0.1:4416"]
    W -- "Fails / throttled" --> P["Optional LUCID_YTDLP_PROXY_URL"]
    P -- "Unset / blocked" --> UF
    S -- "X / Twitter" --> X1["Direct yt-dlp fetch -> Lucid <video> player (comments unavailable)"]
    X1 -- "Protected / deleted / non-video / blocked" --> X2["Fallback embed (plain-text timestamps) or explicit error state"]
    S -- "Upload" --> UP["Resumable chunked upload (init / chunk <=20MB / complete) -> ffprobe validate -> staging"]
```

### Fail-Closed Hetzner WARP + `bgutil` Rules (Phase 1 Step 0 — Owner Approval First)
1. **Explicit owner approval** before running `setup-warp-proxy.sh` on Hetzner (SSH is Tailscale-only; routing mistakes require Hetzner console recovery).
2. **Script MUST fail closed:**
   - Detect existing `warp-cli` registration before calling `registration new`.
   - Snapshot `ip route`, `ip -6 route`, and `/etc/resolv.conf`.
   - Run `warp-cli --accept-tos mode proxy` and `warp-cli --accept-tos proxy port 40000`.
   - Programmatically assert `warp-cli settings` contains `WarpProxy on port 40000` (exit non-zero otherwise — never just a comment!).
   - Arm a 5-minute automatic rollback timer (`systemd-run --on-active=5m /usr/bin/warp-cli disconnect`) **before** calling `warp-cli --accept-tos connect`.
   - After connecting, assert `warp=on` via `curl -fsS -x socks5h://127.0.0.1:40000 https://www.cloudflare.com/cdn-cgi/trace`, unchanged routes/DNS, loopback-only IPv4/IPv6 listeners (`127.0.0.1`/`::1` on `40000` and `4416` — fail startup if `0.0.0.0` or `[::]` appears), and a fresh second SSH session succeeds — only then cancel the rollback timer.
3. **Isolated `bgutil-pot.service`:** Dedicated unprivileged user (or `DynamicUser=yes`), zero app `.env` secrets, read-only code directory, restricted `ReadWritePaths=`, `NoNewPrivileges=true`, `ProtectSystem=strict`, `MemoryMax=384M`, pinned `v2.0.2`.
4. **Sanitized `yt-dlp` subprocess:** `--ignore-config --no-cookies --no-cookies-from-browser`, minimal env (`PATH`, `HOME=/tmp/ytdlp-empty`), zero inherited credentials, zero caller-supplied auth headers.
5. **Phase 1 Step 0 Result (measured 2026-12-28 — fallback triggered per plan):**
   - Installed & verified loopback-only on Hetzner CX33: `warp-svc` (`127.0.0.1:40000`, `warp=on`, `colo=HEL`, `loc=FI`, routes/DNS unchanged, second SSH confirmed, rollback cancelled), `/usr/local/bin/deno` (`2.9.10`), isolated `bgutil-pot.service` v2.0.2 (`127.0.0.1:4416`, `DynamicUser=yes`, `/get_pot` returns valid PO tokens), plugin in `/home/agent/.config/yt-dlp/plugins` (requires `--plugin-dirs` when `HOME` is isolated and `--no-cookies-from-browser`, NOT `--cookies-from-browser ""`).
   - **Result:** Unauthenticated zero-cookie `yt-dlp` hit `Sign in to confirm you're not a bot` on **0/10** attempts from Hetzner direct, WARP Helsinki IPv6, and WARP Helsinki IPv4 across `default`/`web`/`ios`/`android`/`android_vr`/`web_creator`/`mweb` before the PO token step. Residential MacBook IP (`--no-cookies --no-cookies-from-browser`) succeeded immediately (`R3No-fFeiKs | 911`).
   - **Adopted fallback (per plan threshold `< 8/10`):** Primary Hetzner reading/summarizing uses **Gemini native YouTube URL** (zero download, zero bot blocks) + YouTube Data API v3; raw audio/video download tries `LUCID_YTDLP_PROXY_URL` (optional residential/ISP proxy slot) → local/WARP `bgutil` `yt-dlp` (works directly on residential self-hosts) → **resumable direct upload fallback**.

### Database Schema (SQLite WAL, Alembic)
- `users` (`id`, `email`, `password_hash`, `role`, `created_at`)
- `sessions` (`id`, `user_id`, `token_hash`, `csrf_token_hash`, `expires_at`, `user_agent`)
- `passkeys` (`id`, `user_id`, `credential_id`, `public_key`, `sign_count`, `name`)
- `passkey_challenges` (`id`, `challenge`, `purpose`, `expires_at`, `consumed_at`) — single-use expiring challenges
- `api_tokens` (`id`, `user_id`, `token_hash`, `scopes`, `label`, `expires_at`, `last_used_at`, `revoked_at`)
- `provider_credentials` (`id`, `user_id`, `provider`, `key_version`, `ciphertext`, `nonce`, `key_hint`, `updated_at`) — AES-256-GCM under `LUCID_VAULT_KEY`
- `user_settings` (`user_id`, `default_asr`, `default_llm`, `pacing_json`, `prompt_templates_json`, `confirm_threshold_micro_usd`, `per_job_cap_micro_usd`, `monthly_cap_micro_usd`, `updated_at`)
- `channel_presets` (`id`, `user_id`, `name`, `channel_handle_pattern`, `asr_provider`, `llm_model`, `keyterms_json`, `pacing_json`, `default_script`, `prompt_template`)
- `videos` (`id`, `user_id`, `source_url`, `source_sha256`, `platform`, `external_id`, `title`, `channel_name`, `duration_sec`, `thumbnail_url`, `metadata_expires_at`, `overrides_json`, `ingest_status`, `ingest_error`, `created_at`)
- `upload_sessions` (`id`, `user_id`, `server_filename`, `expected_size`, `received_bytes`, `sha256`, `status`, `expires_at`, `created_at`)
- `transcripts` (`id`, `video_id`, `provider`, `language_code`, `timestamps_approx`, `scripts_json`, `words_json`, `created_at`)
- `analyses` (`id`, `video_id`, `kind`, `style`, `format`, `depth`, `model_id`, `payload_json`, `cost_micro_usd`, `created_at`)
- `comments_cache` (`video_id`, `comments_json`, `total_count`, `fetched_at`, `expires_at`) — 30-day YouTube TTL prune/refresh
- `media_artifacts` (`id`, `video_id`, `kind`, `file_path`, `sha256`, `size_bytes`, `duration_ms`, `lufs`, `true_peak_dbtp`, `time_map_json`, `pinned`, `last_accessed_at`, `created_at`)
- `dub_previews` (`id`, `user_id`, `video_id`, `source_sha256`, `provider`, `model_id`, `voice_id`, `canonical_settings_hash`, `preview_artifact_id`, `start_ms`, `duration_ms`, `estimated_micro_usd`, `expires_at`, `consumed_at`, `job_id`)
- `jobs` (`id`, `user_id`, `video_id`, `batch_id`, `idempotency_key`, `kind`, `status`, `progress_pct`, `eta_sec`, `stage_label`, `error_message`, `estimated_micro_usd`, `actual_micro_usd`, `cancel_requested`, `created_at`, `updated_at`)
- `usage_ledger` (`id`, `user_id`, `job_id`, `provider`, `amount_micro_usd`, `month_ym`, `created_at`) — enforces monthly cap
- `rss_feeds` (`id`, `user_id`, `token_hash`, `token_ciphertext`, `label`, `enabled`, `created_at`, `rotated_at`)

### REST, RSS & SSE Endpoints
- **Auth:** `POST /api/auth/login` (rate-limited), `POST /api/auth/logout`, `GET /api/auth/me`, WebAuthn `/api/auth/passkey/*`, PATs `/api/auth/tokens`
- **Public showcase:** `GET /api/showcase` (curated pre-generated sample data for the 3 public YouTube IDs; zero secrets, read-only)
- **Videos & Analysis:** `POST /api/videos/ingest` (`202` + `job_id`), `POST /api/videos/estimate`, `GET /api/videos`, `GET /api/videos/{id}`, `PATCH /api/videos/{id}/overrides`, `DELETE /api/videos/{id}`, `POST /api/videos/{id}/transcribe` (`202`), `POST /api/videos/{id}/analyze`, `POST /api/videos/{id}/comments/refresh`, `POST /api/videos/{id}/ask`
- **Resumable Uploads:** `POST /api/uploads/init`, `PUT /api/uploads/{id}/chunk/{n}`, `POST /api/uploads/{id}/complete`, `DELETE /api/uploads/{id}`
- **Durable Jobs & SSE:** `GET /api/jobs`, `GET /api/jobs/{id}`, `POST /api/jobs/{id}/cancel`, `POST /api/jobs/{id}/retry`, `GET /api/events/stream` (`25 s` heartbeat + `Last-Event-ID`)
- **Media, Pacing & Private RSS (unified path):** `POST /api/videos/{id}/pace/render` (`202`), `GET /api/artifacts/{id}/stream` (session-auth HTTP `206`, `Content-Range`, suffix ranges, `416`, `HEAD`), **`GET /rss/{token}.xml`**, **`GET /rss/{token}/media/{artifact_id}.m4a`** (cookie-less token-auth HTTP `206`, nginx `access_log off`), `POST /api/rss/rotate`
- **Accent Dub (atomic preview gate):** `POST /api/videos/{id}/dub/estimate`, `POST /api/videos/{id}/dub/preview` (`202`), `POST /api/videos/{id}/dub/render` (`202` on valid atomic consumption, `409` on replay/expired/altered/over-cap)
- **Batch, Presets & Settings:** `/api/queue/*` (requires batch total confirmation), `/api/presets/*`, `/api/settings`, `/api/settings/providers`, `/api/settings/models` (returns `{ available, reason }`), `/api/health` (DB, worker heartbeat, FFmpeg mode, WARP loopback, `bgutil /ping` — zero secrets)

### Config, Constants & Safety Limits
- `LUCID_BIND_PORT=8085` (verified free on Hetzner alongside `4416` & `40000`; `8080` and `8090` occupied)
- `LUCID_DEPLOYMENT_MODE=hosted` (Hetzner) | `local` (self-host)
- `MAX_CONCURRENT_FFMPEG_RENDERS=1` (`lucid-worker.service` `MemoryMax=1280M`; `lucid-api.service` `MemoryMax=512M`)
- `LUCID_MEDIA_CACHE_MAX_GB=4` with **`LUCID_DISK_FREE_FLOOR_GB=2`** (reserve space before accepting jobs; never evict active or RSS-pinned artifacts; Hetzner currently has `19 GiB` free / `3.5 GiB` RAM available — recheck pre-deploy)
- `LUCID_UPLOAD_CHUNK_MAX_MB=20`, `LUCID_UPLOAD_MAX_MB=2048`, `LUCID_UPLOAD_MAX_HOURS=4`
- `LUCID_CONFIRM_COST_THRESHOLD_MICRO_USD=250000` (`$0.25`), `LUCID_MAX_JOB_COST_MICRO_USD=5000000` (`$5.00`), `LUCID_MONTHLY_COST_CAP_MICRO_USD=15000000` (`$15.00`)
- `LUCID_DUB_PREVIEW_SEC=30`, `LUCID_DUB_PREVIEW_TTL_MIN=30`, `LUCID_DUB_CHUNK_MAX_SEC=270` (`4.5 min`)
- `LUCID_COMMENTS_TTL_DAYS=30` (YouTube API policy)
- HTML responses always send `Cache-Control: no-transform`; `/rss/` sets `Cache-Control: private, no-store` and `access_log off`.

### Must Not Break
- Git tag `v1-archive` points at commit `5b28038` (never force-push/move/delete).
- Live `https://kural.pragnyalabs.com` (`kural-video-studio.service`, `127.0.0.1:8080`) remains untouched until Phase 1 passes owner review & CodeRabbit Verify and owner approves cutover.
- Existing Hetzner apps, Docker containers, Tailscale (`100.105.162.30`), SSH port 22, nginx sites (`sudo nginx -t` before every `sudo systemctl reload nginx`), and `umami` (`:3031` Tailscale-only).

---

## 5. UI Scope

| Surface | Route / Size | Core Purpose |
| --- | --- | --- |
| Public Homepage | `/` (`1440 px` & `390 px`) | 3-second plain-English pitch + real embedded YouTube video beside interactive 4-icon bar + Pace A/B + AI-converted Accent Dub sample + honest CTAs |
| Signed-in Studio | `/app` & `/app/v/:id?tab=insights\|summary\|comments\|transcript` | Paste YT/X URL bar, real player (YT iframe or X `<video>`) + clickable source link, `packages/companion-ui` 4-icon bar, inline model picker, Pace & Dub actions under player |
| Car Listen | `/app/car` (`390 px` first) | Glanceable commute player (`>= 48 px` targets), Media Session, live synced transcript line, offline cache, Private RSS copy |
| Queue & Presets | `/app/queue` | Playlist/channel batch queue with total cost confirmation + saved channel presets & keyterm glossaries |
| Settings | `/app/settings` | BYOK keys (encrypted), hosted/local availability with reasons, prompt templates, cost caps, per-device module toggles |
| Chrome/Comet MV3 Sidebar | `320–500 px` responsive | Shared `packages/companion-ui` 4-icon bar + `$0` live Natural Pace on page `<video>` + `"Open in Lucid ↗"` |

**Required States Across Every Surface:**
- Single layout-matched skeleton on loading (never stacked, never flashing empty first)
- Calm empty state with one clear next action; duplicate-URL detection
- Embedding disabled (`101`/`150`) → cached player or `"Watch on YouTube ↗"` fallback
- Private, unlisted, live, age-restricted, deleted, or non-video posts (explicit plain-English state + authorized upload offer)
- Comments disabled/empty, and X videos (`"Comments aren't available for X videos"`)
- API quota exhausted, missing/rejected BYOK key, no speech detected, over-cap dub (`"Over your $5.00 job cap"`)
- Session expired, offline PWA playback, job interrupted by restart (retryable)
- Non-Indic video (4-script switcher hidden)
- SSE progress + ETA, disabled states explaining why, keyboard/focus rings, `prefers-reduced-motion`, worst-case Indic/English strings (`break-ui`), `390 px` (0px overflow) and `1440 px`

**Locked Visual Direction (`B · Midnight Cine` + Dark / Light Mode Toggle):**
- **Dark mode (default):** Deep slate-indigo `#090d16` ground, `#101726` studio panels, `#172238` active surfaces, `#22324f` hairlines, `#edf2fa` primary ink, `#8da1be` secondary ink, jade-teal inline highlights (`rgba(45, 212, 191, 0.16)` / `#99f6e4`), champagne-gold Tamil/Sanskrit quotes (`#fbbf24`), electric cyan timestamps (`#38bdf8`), luminous cyan-teal primary CTA (`#22d3ee` / `#06131c` ink).
- **Light mode (toggleable in header + Settings, persisted):** Crisp daylight-adapted slate-paper variant keeping the exact same `56 px` left icon rail, interactive silence-cut waveform & chapter scrubber, and typography (`Sora`, `Public Sans`, `Fira Code`, `Noto Sans Tamil`, `Noto Sans Devanagari`), tuned for WCAG AA contrast on highlights, quotes, timestamps, and Car Listen daylight readability.
- Exact light/dark tokens and component maps will be formalized in `DESIGN.md` at the start of Phase 1.

---

## 6. Test Strategy, Review Focus & Rollout

- **Test-First (`tdd`):** Platform URL parsers, ingest fallback router, isolated `--no-cookies` WARP guard, silence-segment planner & per-chunk timeline aligner, `loudnorm` JSON parser, **concurrent atomic dub preview-gate consumption (`BEGIN IMMEDIATE`)**, integer micro-USD cost caps, BYOK AES-256-GCM versioned vault/rotation, resumable upload validator, and RSS XML/token rotation.
- **No-Network CI Suite:** `cd backend && uv run pytest -v`, `uv run ruff check`, `pnpm -r typecheck`, `pnpm -r test`, `pnpm build`.
- **Real Browser & Device E2E:** Playwright at `1440x900`, `768x1024`, `390x844`, axe-core (`R24`), keyboard-only pass, slow-3G phone check, real Chrome + Comet MV3 extension test on YouTube SPA navigation & X, real phone Car Listen airplane-mode + lock-screen check, `impeccable detect`.
- **Live Paid Smoke Budget (explicit per-phase approval):**
  - P1: `R3No-fFeiKs` 25 s Sarvam REST (`~$0.0022`) + `>30 s` Batch slice (`~$0.004`) + Gemini native YouTube URL summary (`~$0.01–$0.03`) + YouTube Data API v3 (`$0`) → **`<$0.05` total**.
  - P2: Local FFmpeg/Silero VAD MP4 & `-16 LUFS` Car M4A render → **`$0`**.
  - P3: **15 s** ElevenLabs Voice Changer v2 smoke (`~$0.03` at `$0.12/min`; production UI defaults to 30 s preview at `~$0.06`, disclosed upfront on the button) + short Sarvam Dub `bulbul:v3` smoke (`<$0.01`) → **`<$0.05` smoke** (explicitly ask owner OK if running a 30 s `$0.06` live preview check).
- **Review Focus (Top 3 Non-Obvious Failure Modes):**
  1. **WARP proxy-mode lockout, cookie leak & `bgutil` exposure:** Fail-closed settings check + 5-min rollback timer; unprivileged `bgutil-pot.service` loopback-only IPv4/IPv6; sanitized cookie-less `yt-dlp`.
  2. **Per-chunk A/V & transcript drift + FFmpeg `6.1.1` vs `9.1` flags + long-lecture memory:** Executable capability probe; decoded interior/end marker checks `<= 20 ms`; isolated `lucid-worker.service` (`MemoryMax=1280M`) + 720p chunking.
  3. **Atomic dub gate races, RSS cookie-less playback & honest platform limits:** `BEGIN IMMEDIATE` single-use preview consumption; unified `/rss/{token}*` routes with nginx `access_log off`; honest YouTube iframe pacing (`R11`) and X `<video>` playback.
- **Rollout & Cost Estimate:**
  - Phase 1 Step 0 (WARP/`bgutil` 10-video stress test, owner OK first) → Phase 1 → Verify → Owner Gate → Phase 2 → Verify → Owner Gate → Phase 3 → Live Deploy `https://lucid.pragnyalabs.com` → Verify → Owner Cutover Gate for `kural.pragnyalabs.com`.
  - **Estimated Running Cost:** `$0/mo` marginal infra (existing Hetzner CX33 + free WARP + free `bgutil` + free 10k/day YouTube API + Cloudflare). Variable BYOK: `~$0.31/hr` Sarvam single-pass ASR, `~$0.11/hr` Gemini `3.5-flash-lite` static (`~$0.27→$0.54/hr` on `3.8-flash` from Jan 1, 2027 — less with agentic/clipped windows), `$0.12/min` ElevenLabs VC v2 (`$0.06` per 30 s preview, `$7.20/hr`, gated behind `$5.00` job / `$15.00` monthly caps).

---

## 7. Risks & Build Order

1. **Phase 1 (~L) — Riskiest first:**
   - **Step 0 (owner OK first):** Fail-closed Hetzner WARP proxy + unprivileged Deno `bgutil-pot v2.0.2` + 10-video download test (`>= 2 hr` lecture, `--http-chunk-size` vs 10 s proxy limit).
   - Repo archive cleanup (keeping `v1-archive`) & greenfield scaffold (`packages/companion-ui`, `lucid-api`, `lucid-worker`) → auth/versioned vault/deployment-mode router → resumable uploads + platform ingest + single-pass Sarvam + Gemini URL → Landing & Studio UI → `R24` axe/keyboard → P1 CodeRabbit + Verify + Owner Gate.
2. **Phase 2 (~M):**
   - Chunked VAD planner & per-chunk A/V aligner (TDD) → FFmpeg 6.1.1/9.1 MP4 + two-pass `loudnorm` `-16 LUFS` Car M4A → unified `/rss/{token}*` cookie-less `206` → surface-honest `R11` Live Natural Pace → `R14` Car Listen + `R23` Settings/Modules → `R24` → P2 CodeRabbit + Verify + Owner Gate.
3. **Phase 3 (~M–L):**
   - Atomic `BEGIN IMMEDIATE` preview gate & micro-USD ledger (TDD) → ElevenLabs VC v2 (`<=4.5 min` chunker) + Sarvam Dub `"AI voice"` → Batch Queue (total cost confirm) & Channel Presets → Chrome + Comet responsive `320–500 px` MV3 extension (`packages/companion-ui`) → live Hetzner deploy (`lucid-api` + `lucid-worker` + `bgutil-pot` + WARP) → `R24` → P3 CodeRabbit + Verify + Owner Gate.

---

## 8. Owner Decisions Applied

| Owner Decision (Source) | Where Applied in Plan |
| --- | --- |
| Brand **Lucid**, repo `sreenivasanac/lucid`, domain `lucid.pragnyalabs.com`, `v1-archive` preserved, `kural` live untouched | Header, `R1`, `R21`, Must Not Break |
| Default v19 cross-vendor profile + CodeRabbit Verify (`verify: true`, Carrots approved) + owner gate after every phase | `R10`, `R16`, `R22`, Rollout |
| Eightify-grade 4-tab companion (4-icon bar + tooltips + structured highlights + copy/share/tune + Pace/Dub under player) | `R2`, `R6`, `R7`, `R20`, Section 5 |
| Captionless Gemini native YouTube URL + `$0/mo` Hetzner WARP SOCKS5 + `bgutil v2.0.2` + Deno + `LUCID_YTDLP_PROXY_URL` + upload (zero cookies over WARP) | `R5`, Step 0, Section 4 diagram & safety rules |
| BYOK + strictly ToS-safe local/subscription LLM router (hosted vs local boundary; no Antigravity OAuth) | `R8`, Section 2–3 |
| Configurability-first (3 layers: presets → per-video overrides → Settings/Modules hub) | `R15`, `R23`, Section 5 |
| Natural Faster Video (honest per-surface `R11` matrix + rendered Faster MP4) + `-16 LUFS` Car M4A + Private RSS + Car Listen | `R11`–`R14` |
| Audio-track Accent Dub behind atomic 30 s preview (`~$0.06` disclosed) + cost gate + 5-min chunking; **NO GPU lip-sync / Modal** | `R17`, `R18`, Out of Scope |
| Playlist/Channel Batch Queue (total cost confirm) & presets without cluttering primary view | `R15`, `R19`, Section 5 |
| Pre-login `/` with real embedded YouTube player, 6 interactive samples, zero jargon, honest CTAs | `R2`, Section 5 |
| Phase 0 visual direction: **`B · Midnight Cine` + Dark / Light mode toggle** (over A & C) | Section 5, `R24`, `PRODUCT.md`, `preferences.md` |
| Real non-robotic voice/accent roster — **Primary:** Fish Audio `s3-pro` + Sarvam `bulbul:v4-flash`/`v3`/Dub (both keys filed in `.env` 2026-12-28); **Optional BYOK:** ElevenLabs Infinity voices, Gemini 3.8 TTS, Cartesia Sonic 3.6 (no browser `speechSynthesis`, no retiring `George`, no OpenAI retiring TTS) | `R17`, `R18`, Sections 2–4 |
| Phase 0 explicitly approved (`"Pls go ahead"`, 2026-12-28) | Entering Phase 1 harness run |

---

## Cross-Vendor Plan Review Summary (2026-12-28)

Reviewed read-only by **GPT-6.3 Astra** (Review 1: 5 Blocking, 8 Major, 3 Minor) and **Claude Opus 5.6** (Review 2: 6 Blocking, 11 Major, 8 Minor).

### Adopted (All Genuine Blocking, Major & Key Minor Fixes)
- **WARP & `bgutil` safety (Astra #1, #6; Opus B4):** Moved installation & 10-video stress test (`>= 2 hr` talk vs 10 s proxy limit) to **Phase 1 Step 0** behind explicit owner approval; fail-closed `warp-cli settings` check, 5-min auto-disconnect rollback timer, isolated unprivileged `bgutil-pot.service`, sanitized `--ignore-config --no-cookies --no-cookies-from-browser` subprocess, loopback IPv4/IPv6 check.
- **ElevenLabs real pricing, 5-min limit & atomic preview gate (Astra #2, #3; Opus M1, m5):** Corrected pricing to `$0.12/min` (`$0.06` per 30 s preview, `$7.20/hr`, `$14.40/2 hr`), added `<= 4.5 min` chunking & chapter-range dubbing, `15 s` smoke (`~$0.03`) to stay under `<$0.05`, `BEGIN IMMEDIATE` atomic single-use preview consumption with integer micro-USD & concurrent double-confirm test, and explicit `"AI voice"` / `"AI-converted sample"` labels.
- **Zero surprise spend across ALL APIs (Opus B6, M7):** Single paid Sarvam ASR pass with lazy script derivation, `$0.25` per-ingest estimate confirmation, mandatory batch total confirmation (`R19`), `$15.00/mo` ledger cap, corrected Gemini token/hour rates (`~100 tok/s`).
- **Honest per-surface pacing & X video handling (Astra #7; Opus B1, B2):** Replaced `R11` with 5-row surface matrix (**explicitly called out to owner** in Phase 0 approval: Studio YouTube iframe can only skip `>= 1.5 s` pauses post-analysis via supported rates; full live pacing requires direct `<video>` or Chrome/Comet extension); X plays fetched media in Lucid `<video>` with embed fallback and comments-unavailable notice.
- **Hosted vs local boundary & vault separation (Astra #4, #11; Opus B3, m2):** Added `LUCID_DEPLOYMENT_MODE=hosted|local`, disabled `claude` CLI / arbitrary `localhost` Ollama on hosted, gated hosted SIWC on OpenAI approval, separated `LUCID_SESSION_SECRET` from versioned AES-256-GCM `LUCID_VAULT_KEY`, added login rate limits & CSRF checks.
- **Uploads, worker isolation, shared UI, RSS, jobs, A/V & LUFS proofs (Astra #5, #8–#10, #12–#16; Opus B5, M2–M6, M8–M11, m1, m3, m4, m6–m8):** Resumable chunked uploads + disk floor; split `lucid-api`/`lucid-worker`; `packages/companion-ui`; unified `/rss/{token}.xml` + `/rss/{token}/media/{id}.m4a` with encrypted copyable token & pinned episodes; durable `202` jobs + SSE `25 s` heartbeat; per-chunk A/V drift checks `<= 20 ms` + two-pass `loudnorm=print_format=json`; 30-day YouTube comment TTL; Eightify icon-bar spec; responsive `320–500 px` extension; `R23` Settings/Modules; `R24` Accessibility; expanded UI states & strengthened proofs (playing state, `<= 1.5 s` seek, Chrome + Comet + airplane mode).
- **Factual corrections confirmed (Astra #14–#16):** Live ports `8085`/`4416`/`40000` free (`8080`/`8090` occupied), `3.5 GiB` RAM / `19 GiB` disk free, `v1-archive` = `5b28038`, `GHSA-qpv9-8xfj-xx9m` fixed in `2.0.0` (retaining `2.0.2` pin), Cloudflare `125 s` proxy read timeout (keeping `100 s` budget), FFmpeg filter-script flags verified on both Hetzner `6.1.1` and macOS `9.1`.

### Skipped / Noted
- Separate hosted Postgres or Redis job queue: skipped — SQLite WAL + `BEGIN IMMEDIATE` + separate `lucid-worker.service` cleanly handles a single-owner / small indie deployment without extra daemon RAM on the shared CX33.
- Full multi-tenant billing / organization RBAC: explicitly out of scope for personal + MIT self-host v2.
