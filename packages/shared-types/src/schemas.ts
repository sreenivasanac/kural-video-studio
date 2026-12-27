import { z } from 'zod';

// ---------------------------------------------------------------------------
// Core Enums & Primitives
// ---------------------------------------------------------------------------

export const SourcePlatformSchema = z.enum(['youtube', 'x', 'upload']);
export type SourcePlatform = z.infer<typeof SourcePlatformSchema>;

export const VideoStatusSchema = z.enum(['pending', 'ingesting', 'ready', 'error']);
export type VideoStatus = z.infer<typeof VideoStatusSchema>;

export const AsrModeSchema = z.enum([
  'codemix',
  'transcribe',
  'translate',
  'translit',
  'verbatim',
]);
export type AsrMode = z.infer<typeof AsrModeSchema>;

export const ScriptViewSchema = z.enum(['codemix', 'native', 'translit', 'english']);
export type ScriptView = z.infer<typeof ScriptViewSchema>;

export const TimestampGranularitySchema = z.enum(['word', 'chunk', 'interpolated']);
export type TimestampGranularity = z.infer<typeof TimestampGranularitySchema>;

export const StretchEngineSchema = z.enum(['sonic', 'signalsmith']);
export type StretchEngine = z.infer<typeof StretchEngineSchema>;

export const ComputePolicySchema = z.enum(['auto', 'local_only', 'cloud_only']);
export type ComputePolicy = z.infer<typeof ComputePolicySchema>;

export const DeviceProfileSchema = z.enum([
  'extension_desktop',
  'web_desktop',
  'pwa_mobile',
]);
export type DeviceProfile = z.infer<typeof DeviceProfileSchema>;

export const BatchStageSchema = z.enum(['ingest', 'asr', 'summary', 'car_m4a']);
export type BatchStage = z.infer<typeof BatchStageSchema>;

export const PromptTemplateKindSchema = z.enum([
  'summary',
  'chapters',
  'qa',
  'cleanup',
]);
export type PromptTemplateKind = z.infer<typeof PromptTemplateKindSchema>;

export const RenderJobTypeSchema = z.enum(['pace_mp4', 'car_m4a', 'rss_publish']);
export type RenderJobType = z.infer<typeof RenderJobTypeSchema>;

export const RenderJobStatusSchema = z.enum([
  'queued',
  'waiting_daemon',
  'running',
  'completed',
  'failed',
  'cancelled',
]);
export type RenderJobStatus = z.infer<typeof RenderJobStatusSchema>;

export const VoiceAudioProviderSchema = z.enum([
  'elevenlabs_vc_v2',
  'krisp_ac',
  'sarvam_dub',
  'fish_s2_pro',
]);
export type VoiceAudioProvider = z.infer<typeof VoiceAudioProviderSchema>;

export const VoiceLipsyncProviderSchema = z.enum(['musetalk_1_5', 'heygen']);
export type VoiceLipsyncProvider = z.infer<typeof VoiceLipsyncProviderSchema>;

export const VoiceJobStatusSchema = z.enum([
  'preview_running',
  'awaiting_confirmation',
  'confirmed_queued',
  'running',
  'completed',
  'failed',
  'cancelled',
]);
export type VoiceJobStatus = z.infer<typeof VoiceJobStatusSchema>;

export const CostCategorySchema = z.enum([
  'ingest',
  'asr',
  'llm',
  'voice_audio',
  'voice_lipsync',
  'gpu',
]);
export type CostCategory = z.infer<typeof CostCategorySchema>;

export const BatchQueueStatusSchema = z.enum([
  'queued',
  'running',
  'paused',
  'completed',
  'partial_failed',
  'cancelled',
]);
export type BatchQueueStatus = z.infer<typeof BatchQueueStatusSchema>;

export const BatchQueueItemStatusSchema = z.enum([
  'pending',
  'running',
  'done',
  'failed',
  'skipped_budget',
  'cancelled',
]);
export type BatchQueueItemStatus = z.infer<typeof BatchQueueItemStatusSchema>;

export const SanctionedLlmProviderSchema = z.enum([
  'openai_byok',
  'openai_siwc',
  'anthropic_byok',
  'claude_cli',
  'gemini_byok',
  'openrouter_byok',
  'ollama',
  'lmstudio',
  'apple_fm',
  'mlx_local',
]);
export type SanctionedLlmProvider = z.infer<typeof SanctionedLlmProviderSchema>;

// ---------------------------------------------------------------------------
// 3-Layer Config Schemas (Section 9.2 of DESIGN_PLAN.md)
// ---------------------------------------------------------------------------

export const PacingConfigSchema = z.object({
  base_speed: z.number().min(0.75).max(2.0).default(1.2),
  pause_floor_ms: z.number().int().min(150).max(500).default(220),
  breath_pad_ms: z.number().int().min(30).max(200).default(80),
  silence_speed: z.number().min(1.25).max(4.0).default(2.6),
  vad_threshold: z.number().min(0.2).max(0.85).default(0.5),
  filler_trim_enabled: z.boolean().default(false),
  adaptive_curve_enabled: z.boolean().default(true),
  target_syllables_per_sec: z.number().min(3.5).max(7.0).default(5.2),
  adaptive_min_speed: z.number().min(0.8).max(1.2).default(0.95),
  adaptive_max_speed: z.number().min(1.2).max(2.2).default(1.65),
  stretch_engine: StretchEngineSchema.default('sonic'),
});
export type PacingConfig = z.infer<typeof PacingConfigSchema>;

export const CarExportConfigSchema = z.object({
  enabled: z.boolean().default(true),
  audio_bitrate_kbps: z.union([
    z.literal(64),
    z.literal(96),
    z.literal(128),
    z.literal(192),
  ]).default(128),
  target_lufs: z.number().min(-20).max(-12).default(-16),
  embed_chapters: z.boolean().default(true),
  auto_publish_to_rss: z.boolean().default(true),
});
export type CarExportConfig = z.infer<typeof CarExportConfigSchema>;

export const ComputeAndBudgetConfigSchema = z.object({
  compute_policy: ComputePolicySchema.default('auto'),
  allow_supadata_fallback: z.boolean().default(true),
  max_auto_spend_usd: z.number().min(0).max(5).default(0.5),
  require_confirm_above_usd: z.number().min(0).max(10).default(0.5),
  daily_cap_usd: z.number().min(0).max(50).default(3.0),
  monthly_budget_usd: z.number().min(1).max(200).default(15.0),
});
export type ComputeAndBudgetConfig = z.infer<typeof ComputeAndBudgetConfigSchema>;

export const BatchQueueDefaultsSchema = z.object({
  default_stages: z.array(BatchStageSchema).default(['ingest', 'asr', 'summary']),
  max_items_per_playlist: z.number().int().min(1).max(200).default(25),
  concurrency_local: z.number().int().min(1).max(4).default(2),
  concurrency_cloud: z.number().int().min(1).max(2).default(1),
  max_item_cost_usd: z.number().min(0).max(5).default(0.5),
  max_queue_cost_usd: z.number().min(0).max(25).default(3.0),
});
export type BatchQueueDefaults = z.infer<typeof BatchQueueDefaultsSchema>;

export const DeviceModulesConfigSchema = z.object({
  device_profile: DeviceProfileSchema,
  read: z.boolean().default(true),
  live_pace: z.boolean().default(true),
  render_pace: z.boolean().default(true),
  car_audio: z.boolean().default(true),
  voice_accent: z.boolean().default(false),
  voice_lipsync: z.boolean().default(false),
  batch_queue: z.boolean().default(true),
  default_tab: z.string().default('read'),
  compact_density: z.boolean().default(false),
  updated_at: z.string().optional(),
});
export type DeviceModulesConfig = z.infer<typeof DeviceModulesConfigSchema>;

export const EffectiveVideoConfigSchema = z.object({
  channel_preset_id: z.string().nullable().default(null),
  keyterm_pack_id: z.string().nullable().default(null),
  extra_keyterms: z.array(z.string()).max(50).default([]),
  asr_provider_chain: z
    .array(z.string())
    .default(['captions', 'sarvam:saaras:v4', 'gemini-3.5-flash', 'indicconformer']),
  asr_mode: AsrModeSchema.default('codemix'),
  enable_kikiwake_router: z.boolean().default(true),
  prompt_template_id: z.string().default('tpl_discourse_study'),
  llm_provider_chain: z
    .array(z.string())
    .default(['gemini_byok', 'openai_siwc', 'claude_cli', 'ollama']),
  default_script_view: ScriptViewSchema.default('codemix'),
  pacing: PacingConfigSchema.default({}),
  car_export: CarExportConfigSchema.default({}),
  compute_budget: ComputeAndBudgetConfigSchema.default({}),
  chapter_range_start_ms: z.number().int().nullable().default(null),
  chapter_range_end_ms: z.number().int().nullable().default(null),
});
export type EffectiveVideoConfig = z.infer<typeof EffectiveVideoConfigSchema>;

// ---------------------------------------------------------------------------
// 12 Domain Models (Section 2.2 of DESIGN_PLAN.md)
// ---------------------------------------------------------------------------

export const DetectedLangSchema = z.object({
  lang: z.string(),
  ratio: z.number().min(0).max(1),
});
export type DetectedLang = z.infer<typeof DetectedLangSchema>;

export const MediaCacheInfoSchema = z.object({
  audio_path: z.string().nullable().optional(),
  video_path: z.string().nullable().optional(),
  codec: z.string().optional(),
  bytes: z.number().int().nonnegative().optional(),
  sha256: z.string().optional(),
  cache_host: z.enum(['daemon', 'server', 'sample']).optional(),
});
export type MediaCacheInfo = z.infer<typeof MediaCacheInfoSchema>;

export const VideoSchema = z.object({
  id: z.string(),
  source_platform: SourcePlatformSchema,
  source_id: z.string(),
  source_url: z.string(),
  title: z.string(),
  channel_id: z.string().nullable().optional(),
  channel_name: z.string().nullable().optional(),
  duration_sec: z.number().int().nonnegative().nullable().optional(),
  thumbnail_url: z.string().nullable().optional(),
  detected_langs_json: z.array(DetectedLangSchema).default([]),
  media_cache_json: MediaCacheInfoSchema.nullable().optional(),
  matched_preset_id: z.string().nullable().optional(),
  has_cached_audio: z.boolean().optional(),
  has_cached_video: z.boolean().optional(),
  overrides_json: z.record(z.unknown()).default({}),
  status: VideoStatusSchema,
  created_at: z.string(),
  updated_at: z.string(),
  is_sample: z.boolean().optional(),
});
export type Video = z.infer<typeof VideoSchema>;

export const WordTimingSchema = z.object({
  w: z.string(),
  s: z.number().int().nonnegative(),
  e: z.number().int().nonnegative(),
  c: z.number().min(0).max(1).optional(),
});
export type WordTiming = z.infer<typeof WordTimingSchema>;

export const TranscriptSegmentSchema = z.object({
  id: z.string(),
  transcript_id: z.string(),
  seq: z.number().int().nonnegative(),
  start_ms: z.number().int().nonnegative(),
  end_ms: z.number().int().nonnegative(),
  speaker: z.string().nullable().optional(),
  text_codemix: z.string(),
  text_native: z.string().nullable().optional(),
  text_translit: z.string().nullable().optional(),
  text_english: z.string().nullable().optional(),
  words_json: z.array(WordTimingSchema).nullable().optional(),
  avg_confidence: z.number().min(0).max(1).nullable().optional(),
});
export type TranscriptSegment = z.infer<typeof TranscriptSegmentSchema>;

export const TranscriptSchema = z.object({
  id: z.string(),
  video_id: z.string(),
  provider: z.string(),
  mode: AsrModeSchema,
  language_code: z.string().nullable().optional(),
  keyterm_pack_id: z.string().nullable().optional(),
  timestamp_granularity: TimestampGranularitySchema,
  diarized: z.boolean().default(false),
  is_active: z.boolean().default(true),
  cost_usd_micros: z.number().int().nonnegative().default(0),
  metadata_json: z.record(z.unknown()).nullable().optional(),
  created_at: z.string(),
  segments: z.array(TranscriptSegmentSchema).default([]),
});
export type Transcript = z.infer<typeof TranscriptSchema>;

export const ChapterItemSchema = z.object({
  title: z.string(),
  start_ms: z.number().int().nonnegative(),
  end_ms: z.number().int().nonnegative().optional(),
  duration_label: z.string().optional(),
  takeaways: z.array(z.string()).default([]),
});
export type ChapterItem = z.infer<typeof ChapterItemSchema>;

export const SummaryPointSchema = z.object({
  start_ms: z.number().int().nonnegative(),
  text: z.string(),
});
export type SummaryPoint = z.infer<typeof SummaryPointSchema>;

export const SummaryStructuredSchema = z
  .object({
    points: z.array(SummaryPointSchema).default([]),
    chapters: z.array(ChapterItemSchema).default([]),
    quotes: z.array(SummaryPointSchema).default([]),
    glossary: z
      .array(
        z.object({
          term: z.string(),
          meaning: z.string(),
          script_hint: z.string().optional(),
        }),
      )
      .default([]),
    synthetic_demo: z.boolean().optional(),
    fallback: z.boolean().optional(),
  })
  .passthrough();
export type SummaryStructured = z.infer<typeof SummaryStructuredSchema>;

export const SummarySchema = z.object({
  id: z.string(),
  video_id: z.string(),
  transcript_id: z.string(),
  prompt_template_id: z.string().nullable().optional(),
  llm_provider: z.string(),
  llm_model: z.string(),
  content_md: z.string(),
  structured_json: SummaryStructuredSchema.nullable().optional(),
  input_tokens: z.number().int().nonnegative().nullable().optional(),
  output_tokens: z.number().int().nonnegative().nullable().optional(),
  cost_usd_micros: z.number().int().nonnegative().default(0),
  latency_ms: z.number().int().nonnegative().nullable().optional(),
  created_at: z.string(),
});
export type Summary = z.infer<typeof SummarySchema>;

export const MatchRulesSchema = z.object({
  channel_ids: z.array(z.string()).default([]),
  channel_handles: z.array(z.string()).default([]),
  title_regex: z.string().nullable().default(null),
});
export type MatchRules = z.infer<typeof MatchRulesSchema>;

export const ChannelPresetSchema = z.object({
  id: z.string(),
  name: z.string(),
  match_rules_json: MatchRulesSchema.default({}),
  asr_provider_chain_json: z.array(z.string()).default([]),
  keyterm_pack_id: z.string().nullable().optional(),
  prompt_template_id: z.string().nullable().optional(),
  pacing_preset_json: PacingConfigSchema.default({}),
  auto_car_export: z.boolean().default(false),
  priority: z.number().int().default(100),
  is_builtin: z.boolean().default(false),
  updated_at: z.string(),
});
export type ChannelPreset = z.infer<typeof ChannelPresetSchema>;

export const KeytermEntrySchema = z.object({
  term: z.string(),
  script_hint: z.string().optional(),
  aliases: z.array(z.string()).default([]),
});
export type KeytermEntry = z.infer<typeof KeytermEntrySchema>;

export const KeytermPackSchema = z.object({
  id: z.string(),
  name: z.string(),
  language_tags_json: z.array(z.string()).default([]),
  terms_json: z.array(KeytermEntrySchema).max(50).default([]),
  description: z.string().nullable().optional(),
  updated_at: z.string(),
});
export type KeytermPack = z.infer<typeof KeytermPackSchema>;

export const PromptTemplateSchema = z.object({
  id: z.string(),
  name: z.string(),
  kind: PromptTemplateKindSchema,
  system_prompt: z.string(),
  user_prompt_template: z.string(),
  output_schema_json: z.record(z.unknown()).nullable().optional(),
  preferred_llm_json: z
    .object({
      provider: z.string(),
      model: z.string(),
    })
    .nullable()
    .optional(),
  is_default: z.boolean().default(false),
  updated_at: z.string(),
});
export type PromptTemplate = z.infer<typeof PromptTemplateSchema>;

export const RenderJobSchema = z.object({
  id: z.string(),
  video_id: z.string(),
  transcript_id: z.string().nullable().optional(),
  job_type: RenderJobTypeSchema,
  compute_target: z.enum(['local_daemon', 'hetzner_cpu']),
  params_json: z.record(z.unknown()).default({}),
  status: RenderJobStatusSchema,
  progress_pct: z.number().int().min(0).max(100).default(0),
  output_path: z.string().nullable().optional(),
  output_duration_sec: z.number().int().nonnegative().nullable().optional(),
  output_bytes: z.number().int().nonnegative().nullable().optional(),
  time_map_json: z.array(z.tuple([z.number(), z.number()])).nullable().optional(),
  in_rss_feed: z.boolean().default(false),
  error_message: z.string().nullable().optional(),
  created_at: z.string(),
  completed_at: z.string().nullable().optional(),
});
export type RenderJob = z.infer<typeof RenderJobSchema>;

export const VoiceJobSchema = z.object({
  id: z.string(),
  video_id: z.string(),
  transcript_id: z.string().nullable().optional(),
  audio_provider: VoiceAudioProviderSchema,
  lipsync_provider: VoiceLipsyncProviderSchema.nullable().optional(),
  range_start_ms: z.number().int().nonnegative(),
  range_end_ms: z.number().int().nonnegative(),
  params_json: z.record(z.unknown()).default({}),
  status: VoiceJobStatusSchema,
  preview_start_ms: z.number().int().nonnegative().default(0),
  preview_duration_sec: z.number().int().positive().default(30),
  preview_asset_path: z.string().nullable().optional(),
  estimated_cost_micros: z.number().int().nonnegative(),
  confirmation_token: z.string().nullable().optional(),
  confirmation_expires_at: z.string().nullable().optional(),
  confirmed_at: z.string().nullable().optional(),
  actual_cost_micros: z.number().int().nonnegative().default(0),
  output_asset_path: z.string().nullable().optional(),
  error_message: z.string().nullable().optional(),
  created_at: z.string(),
  completed_at: z.string().nullable().optional(),
});
export type VoiceJob = z.infer<typeof VoiceJobSchema>;

export const VoicePreviewResultSchema = z.object({
  job: VoiceJobSchema,
  preview_url: z.string(),
  preview_cost_micros: z.number().int().nonnegative(),
  preview_cost_usd: z.number().nonnegative(),
  estimated_full_cost_micros: z.number().int().nonnegative(),
  estimated_full_cost_usd: z.number().nonnegative(),
  confirmation_token: z.string(),
  confirmation_expires_at: z.string(),
});
export type VoicePreviewResult = z.infer<typeof VoicePreviewResultSchema>;

export const CostLedgerEntrySchema = z.object({
  id: z.string(),
  video_id: z.string().nullable().optional(),
  video_title: z.string().nullable().optional(),
  batch_queue_id: z.string().nullable().optional(),
  category: CostCategorySchema,
  provider: z.string(),
  units_consumed: z.number().nonnegative(),
  unit_type: z.enum(['audio_sec', 'tokens', 'credits', 'gpu_sec']),
  estimated_cost_micros: z.number().int().nonnegative(),
  actual_cost_micros: z.number().int().nonnegative(),
  is_preview: z.boolean().default(false),
  created_at: z.string(),
});
export type CostLedgerEntry = z.infer<typeof CostLedgerEntrySchema>;

export const BatchQueueItemSchema = z.object({
  id: z.string(),
  queue_id: z.string(),
  video_id: z.string().nullable().optional(),
  source_url: z.string(),
  title: z.string().nullable().optional(),
  position: z.number().int().nonnegative(),
  status: BatchQueueItemStatusSchema,
  attempt_count: z.number().int().nonnegative().default(0),
  next_retry_at: z.string().nullable().optional(),
  estimated_cost_micros: z.number().int().nonnegative().default(0),
  actual_cost_micros: z.number().int().nonnegative().default(0),
  last_error: z.string().nullable().optional(),
});
export type BatchQueueItem = z.infer<typeof BatchQueueItemSchema>;

export const BatchQueueSchema = z.object({
  id: z.string(),
  name: z.string(),
  source_type: z.enum(['playlist', 'channel', 'url_list']),
  source_url: z.string().nullable().optional(),
  preset_id: z.string().nullable().optional(),
  pipeline_stages_json: z.array(BatchStageSchema),
  status: BatchQueueStatusSchema,
  concurrency: z.number().int().min(1).default(1),
  max_item_cost_micros: z.number().int().nonnegative(),
  max_total_cost_micros: z.number().int().nonnegative(),
  spent_cost_micros: z.number().int().nonnegative().default(0),
  items: z.array(BatchQueueItemSchema).default([]),
  created_at: z.string(),
  updated_at: z.string(),
});
export type BatchQueue = z.infer<typeof BatchQueueSchema>;

// ---------------------------------------------------------------------------
// API Auxiliary Contracts
// ---------------------------------------------------------------------------

export const PacingEstimateSchema = z.object({
  original_sec: z.number().int().nonnegative(),
  paced_sec: z.number().int().nonnegative(),
  saved_sec: z.number().int().nonnegative(),
  saved_pct: z.number().min(0).max(90),
  estimated_cost_micros: z.number().int().nonnegative().default(0),
  compute_target: z.enum(['browser_vad', 'local_daemon', 'hetzner_cpu']).default('local_daemon'),
});
export type PacingEstimate = z.infer<typeof PacingEstimateSchema>;

export const CostSummarySchema = z.object({
  month_spent_micros: z.number().int().nonnegative(),
  monthly_budget_micros: z.number().int().nonnegative(),
  today_spent_micros: z.number().int().nonnegative(),
  daily_cap_micros: z.number().int().nonnegative(),
  by_category: z.record(z.number().int().nonnegative()).default({}),
});
export type CostSummary = z.infer<typeof CostSummarySchema>;

export const DaemonStatusSchema = z.object({
  online: z.boolean(),
  hostname: z.string().nullable().optional(),
  tailscale_url: z.string().nullable().optional(),
  last_heartbeat_at: z.string().nullable().optional(),
  capabilities: z.array(z.string()).default([]),
});
export type DaemonStatus = z.infer<typeof DaemonStatusSchema>;

export const HealthProbeResultSchema = z.object({
  target: z.string(),
  status: z.enum(['connected', 'cors_blocked', 'offline', 'missing_key']),
  latency_ms: z.number().nonnegative().nullable().optional(),
  detail: z.string(),
  models: z.array(z.string()).default([]),
});
export type HealthProbeResult = z.infer<typeof HealthProbeResultSchema>;

export const PersonalAccessTokenSchema = z.object({
  id: z.string(),
  label: z.string(),
  prefix: z.string(),
  scopes: z.array(z.string()),
  last_used_at: z.string().nullable().optional(),
  created_at: z.string(),
  token_once: z.string().optional(),
});
export type PersonalAccessToken = z.infer<typeof PersonalAccessTokenSchema>;

export const PasskeyCredentialSchema = z.object({
  id: z.string(),
  credential_id: z.string(),
  label: z.string(),
  transports: z.array(z.string()).default([]),
  last_used_at: z.string().nullable().optional(),
  created_at: z.string(),
});
export type PasskeyCredential = z.infer<typeof PasskeyCredentialSchema>;

export const PasskeyOptionsSchema = z.object({
  challenge_id: z.string(),
  public_key: z.record(z.unknown()),
});
export type PasskeyOptions = z.infer<typeof PasskeyOptionsSchema>;

export const QaAnswerSchema = z.object({
  id: z.string(),
  question: z.string(),
  answer: z.string(),
  citations: z.array(
    z.object({
      start_ms: z.number().int().nonnegative(),
      excerpt: z.string(),
    }),
  ),
  llm_provider: z.string(),
  llm_model: z.string(),
  cost_usd_micros: z.number().int().nonnegative().default(0),
  created_at: z.string(),
});
export type QaAnswer = z.infer<typeof QaAnswerSchema>;

export const AuthUserSchema = z.object({
  id: z.string(),
  email: z.string(),
  display_name: z.string().optional(),
  is_admin: z.boolean().optional(),
  has_rss_token: z.boolean().optional(),
  passkey_enrolled: z.boolean().default(false),
  rss_feed_url: z.string().optional(),
});
export type AuthUser = z.infer<typeof AuthUserSchema>;

// ---------------------------------------------------------------------------
// Formatting & Deterministic Pacing Utilities
// ---------------------------------------------------------------------------

export function microsToUsd(micros: number): number {
  return micros / 1_000_000;
}

export function usdToMicros(usd: number): number {
  return Math.round(usd * 1_000_000);
}

export function formatUsd(usd: number): string {
  return `$${usd.toFixed(2)}`;
}

export function formatMicrosUsd(micros: number): string {
  return formatUsd(microsToUsd(micros));
}

export function formatDuration(seconds: number): string {
  const safe = Math.max(0, Math.round(seconds));
  const hours = Math.floor(safe / 3600);
  const mins = Math.floor((safe % 3600) / 60);
  if (hours > 0) {
    return `${hours}h ${mins}m`;
  }
  if (mins > 0) {
    return `${mins}m`;
  }
  return `${safe}s`;
}

export function formatTimestamp(ms: number): string {
  const totalSec = Math.max(0, Math.floor(ms / 1000));
  const hours = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  const mm = String(mins).padStart(2, '0');
  const ss = String(secs).padStart(2, '0');
  return hours > 0 ? `${hours}:${mm}:${ss}` : `${mm}:${ss}`;
}

export function estimatePacedDuration(
  origSec: number,
  pacing: Pick<
    PacingConfig,
    'pause_floor_ms' | 'breath_pad_ms' | 'filler_trim_enabled' | 'base_speed'
  >,
): PacingEstimate {
  const pauseFloorSec = pacing.pause_floor_ms / 1000;
  const speedBoost = Math.round((pacing.base_speed - 1.2) * 28);
  const rawPct =
    33 +
    (0.25 - pauseFloorSec) * 60 +
    (pacing.filler_trim_enabled ? 3 : 0) -
    (pacing.breath_pad_ms - 80) * 0.05 +
    speedBoost;
  const savedPct = Math.max(15, Math.min(52, Math.round(rawPct)));
  const pacedSec = Math.round(origSec * (1 - savedPct / 100));
  return {
    original_sec: origSec,
    paced_sec: pacedSec,
    saved_sec: Math.max(0, origSec - pacedSec),
    saved_pct: savedPct,
    estimated_cost_micros: 0,
    compute_target: 'local_daemon',
  };
}

export function mapOrigToPaced(
  timeMap: number[][] | null | undefined,
  origMs: number,
): number {
  if (!timeMap || timeMap.length === 0) return Math.max(0, origMs);
  if (origMs <= timeMap[0][0]) return timeMap[0][1];
  const last = timeMap[timeMap.length - 1];
  if (origMs >= last[0]) return last[1];

  let lo = 0;
  let hi = timeMap.length - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (timeMap[mid][0] <= origMs) lo = mid;
    else hi = mid;
  }
  const [o0, p0] = timeMap[lo];
  const [o1, p1] = timeMap[hi];
  if (o1 === o0) return p0;
  return Math.round(p0 + ((origMs - o0) / (o1 - o0)) * (p1 - p0));
}

export function mapPacedToOrig(
  timeMap: number[][] | null | undefined,
  pacedMs: number,
): number {
  if (!timeMap || timeMap.length === 0) return Math.max(0, pacedMs);
  if (pacedMs <= timeMap[0][1]) return timeMap[0][0];
  const last = timeMap[timeMap.length - 1];
  if (pacedMs >= last[1]) return last[0];

  let lo = 0;
  let hi = timeMap.length - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (timeMap[mid][1] <= pacedMs) lo = mid;
    else hi = mid;
  }
  const [o0, p0] = timeMap[lo];
  const [o1, p1] = timeMap[hi];
  if (p1 === p0) return o0;
  return Math.round(o0 + ((pacedMs - p0) / (p1 - p0)) * (o1 - o0));
}
