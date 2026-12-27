import {
  AuthUserSchema,
  BatchQueueSchema,
  ChannelPresetSchema,
  CostLedgerEntrySchema,
  CostSummarySchema,
  DaemonStatusSchema,
  DeviceModulesConfigSchema,
  EffectiveVideoConfigSchema,
  HealthProbeResultSchema,
  KeytermPackSchema,
  PacingEstimateSchema,
  PasskeyCredentialSchema,
  PasskeyOptionsSchema,
  PersonalAccessTokenSchema,
  PromptTemplateSchema,
  QaAnswerSchema,
  RenderJobSchema,
  SummarySchema,
  TranscriptSchema,
  VideoSchema,
  VoiceJobSchema,
  VoicePreviewResultSchema,
  type AsrMode,
  type AuthUser,
  type BatchQueue,
  type BatchStage,
  type ChannelPreset,
  type CostLedgerEntry,
  type CostSummary,
  type DaemonStatus,
  type DeviceModulesConfig,
  type DeviceProfile,
  type EffectiveVideoConfig,
  type HealthProbeResult,
  type KeytermPack,
  type PacingConfig,
  type PacingEstimate,
  type PasskeyCredential,
  type PasskeyOptions,
  type PersonalAccessToken,
  type PromptTemplate,
  type QaAnswer,
  type RenderJob,
  type RenderJobType,
  type ScriptView,
  type Summary,
  type TimestampGranularity,
  type Transcript,
  type Video,
  type VoiceAudioProvider,
  type VoiceJob,
  type VoiceLipsyncProvider,
  type VoicePreviewResult,
} from './schemas.js';
import { z } from 'zod';

export class KuralApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly detail: unknown;

  constructor(status: number, code: string, message: string, detail?: unknown) {
    super(message);
    this.name = 'KuralApiError';
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

export interface KuralApiClientOptions {
  token?: string;
  fetchImpl?: typeof fetch;
}

export interface IngestVideoRequest {
  url: string;
  title?: string;
  channel_id?: string;
  channel_name?: string;
  duration_sec?: number;
  thumbnail_url?: string;
  captions_raw?: string;
  captions_format?: 'json3' | 'vtt';
  language_code?: string;
  segments?: Array<Record<string, unknown>>;
  timestamp_granularity?: TimestampGranularity;
}

export interface IngestVideoResult {
  video_id: string;
  transcript_id: string | null;
  deduplicated: boolean;
  video: Video;
}

export interface CreateBatchQueueRequest {
  name?: string;
  source_type: 'playlist' | 'channel' | 'url_list';
  source_url?: string;
  urls?: string[];
  preset_id?: string | null;
  pipeline_stages: BatchStage[];
  max_item_cost_micros: number;
  max_total_cost_micros: number;
  concurrency?: number;
}

export interface CreateVoicePreviewRequest {
  video_id: string;
  transcript_id?: string | null;
  audio_provider: VoiceAudioProvider;
  lipsync_provider?: VoiceLipsyncProvider | null;
  range_start_ms: number;
  range_end_ms: number;
  preview_start_ms?: number;
  preview_duration_sec?: number;
  params?: {
    target_accent?: string;
    speaker?: string;
    accent_strength?: number;
    melody_preservation?: number;
    cadence_preservation?: number;
    accent?: number;
    melody?: number;
    cadence?: number;
  };
}

export interface ConfirmVoiceJobRequest {
  confirmation_token: string;
  approved_max_cost_micros: number;
}

type JsonDict = Record<string, unknown>;

function mapVideoFromApi(raw: unknown): Video {
  const obj = (raw ?? {}) as JsonDict;
  const detected = Array.isArray(obj.detected_langs_json)
    ? obj.detected_langs_json
    : Array.isArray(obj.detected_langs)
      ? obj.detected_langs
      : [];
  const overrides =
    obj.overrides_json && typeof obj.overrides_json === 'object'
      ? obj.overrides_json
      : obj.overrides && typeof obj.overrides === 'object'
        ? obj.overrides
        : {};
  return VideoSchema.parse({
    ...obj,
    has_cached_audio:
      typeof obj.has_cached_audio === 'boolean' ? obj.has_cached_audio : undefined,
    has_cached_video:
      typeof obj.has_cached_video === 'boolean' ? obj.has_cached_video : undefined,
    detected_langs_json: detected,
    overrides_json: overrides,
  });
}

function mapTranscriptFromApi(raw: unknown): Transcript {
  const obj = (raw ?? {}) as JsonDict;
  const trnId = String(obj.id ?? '');
  const segs = Array.isArray(obj.segments) ? obj.segments : [];
  return TranscriptSchema.parse({
    ...obj,
    segments: segs.map((seg, idx) => {
      const s = (seg ?? {}) as JsonDict;
      return {
        ...s,
        id: String(s.id ?? `${trnId}_seg_${s.seq ?? idx}`),
        transcript_id: String(s.transcript_id ?? trnId),
        words_json: Array.isArray(s.words_json)
          ? s.words_json
          : Array.isArray(s.words)
            ? s.words
            : null,
      };
    }),
  });
}

function mapDeviceModulesFromApi(raw: unknown): DeviceModulesConfig {
  const obj = (raw ?? {}) as JsonDict;
  const enabled =
    obj.enabled_modules && typeof obj.enabled_modules === 'object'
      ? (obj.enabled_modules as Record<string, boolean>)
      : {};
  return DeviceModulesConfigSchema.parse({
    device_profile: obj.device_profile,
    read: obj.read ?? enabled.read ?? true,
    live_pace: obj.live_pace ?? enabled.live_pace ?? true,
    render_pace: obj.render_pace ?? enabled.render_pace ?? true,
    car_audio: obj.car_audio ?? enabled.car_audio ?? true,
    voice_accent: obj.voice_accent ?? enabled.voice_accent ?? false,
    voice_lipsync: obj.voice_lipsync ?? enabled.voice_lipsync ?? false,
    batch_queue: obj.batch_queue ?? enabled.batch_queue ?? true,
    default_tab: obj.default_tab ?? 'read',
    compact_density: obj.compact_density ?? false,
    updated_at: typeof obj.updated_at === 'string' ? obj.updated_at : undefined,
  });
}

function mapPatFromApi(raw: unknown): PersonalAccessToken {
  const obj = (raw ?? {}) as JsonDict;
  return PersonalAccessTokenSchema.parse({
    id: obj.id,
    label: obj.label ?? obj.name ?? 'Extension Token',
    prefix: obj.prefix ?? 'kural_pat_',
    scopes: Array.isArray(obj.scopes) ? obj.scopes : ['read', 'ingest', 'pace'],
    last_used_at: obj.last_used_at ?? null,
    created_at: obj.created_at,
    token_once:
      typeof obj.token_once === 'string'
        ? obj.token_once
        : typeof obj.plaintext_token === 'string'
          ? obj.plaintext_token
          : undefined,
  });
}

function mapBatchQueueFromApi(raw: unknown): BatchQueue {
  const obj = (raw ?? {}) as JsonDict;
  const stages = Array.isArray(obj.pipeline_stages_json)
    ? obj.pipeline_stages_json
    : Array.isArray(obj.pipeline_stages)
      ? obj.pipeline_stages
      : [];
  return BatchQueueSchema.parse({
    ...obj,
    pipeline_stages_json: stages,
    items: Array.isArray(obj.items) ? obj.items : [],
  });
}

export function createKuralApiClient(
  baseUrl: string = '',
  options: KuralApiClientOptions = {},
) {
  const normalizedBase = baseUrl.replace(/\/+$/, '');
  const fetchFn = options.fetchImpl ?? globalThis.fetch.bind(globalThis);

  async function request<T>(
    path: string,
    init: RequestInit = {},
    schema?: z.ZodType<T, z.ZodTypeDef, unknown>,
  ): Promise<T> {
    const headers = new Headers(init.headers);
    if (!headers.has('Accept')) headers.set('Accept', 'application/json');
    if (init.body && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json');
    }
    if (options.token && !headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${options.token}`);
    }

    const res = await fetchFn(`${normalizedBase}${path}`, {
      ...init,
      headers,
      credentials: 'include',
    });

    if (res.status === 204) {
      return undefined as T;
    }

    const text = await res.text();
    let payload: unknown = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch {
        payload = text;
      }
    }

    if (!res.ok) {
      const errObj =
        payload && typeof payload === 'object' ? (payload as Record<string, unknown>) : {};
      const code =
        typeof errObj.code === 'string' ? errObj.code : `HTTP_${res.status}`;
      const message =
        typeof errObj.detail === 'string'
          ? errObj.detail
          : typeof errObj.message === 'string'
            ? errObj.message
            : `Request failed with status ${res.status}`;
      throw new KuralApiError(res.status, code, message, payload);
    }

    if (schema) {
      return schema.parse(payload);
    }
    return payload as T;
  }

  return {
    // Auth
    login: async (email: string, password: string): Promise<AuthUser> => {
      const data = await request<{ user: unknown; expires_at: string }>(
        '/api/auth/login',
        { method: 'POST', body: JSON.stringify({ email, password }) },
      );
      return AuthUserSchema.parse(data.user ?? data);
    },

    logout: async (): Promise<{ ok: boolean }> => {
      await request<void>('/api/auth/logout', { method: 'POST' });
      return { ok: true };
    },

    getMe: (): Promise<AuthUser> =>
      request('/api/auth/me', { method: 'GET' }, AuthUserSchema),

    listPats: async (): Promise<PersonalAccessToken[]> => {
      const rows = await request<JsonDict[]>('/api/auth/tokens', { method: 'GET' });
      return (rows ?? []).filter((r) => !r.revoked_at).map(mapPatFromApi);
    },

    createPat: async (
      label: string,
      scopes: string[] = ['read', 'ingest', 'pace'],
    ): Promise<PersonalAccessToken> => {
      const row = await request<JsonDict>('/api/auth/tokens', {
        method: 'POST',
        body: JSON.stringify({ name: label, scopes }),
      });
      return mapPatFromApi(row);
    },

    revokePat: async (patId: string): Promise<{ ok: boolean }> => {
      await request<void>(`/api/auth/tokens/${encodeURIComponent(patId)}`, {
        method: 'DELETE',
      });
      return { ok: true };
    },

    listPasskeys: (): Promise<PasskeyCredential[]> =>
      request(
        '/api/auth/passkeys',
        { method: 'GET' },
        z.array(PasskeyCredentialSchema),
      ),

    deletePasskey: async (passkeyId: string): Promise<{ ok: boolean }> => {
      await request<void>(`/api/auth/passkeys/${encodeURIComponent(passkeyId)}`, {
        method: 'DELETE',
      });
      return { ok: true };
    },

    beginPasskeyRegister: (label: string = 'Passkey'): Promise<PasskeyOptions> =>
      request(
        '/api/auth/passkeys/register/options',
        { method: 'POST', body: JSON.stringify({ label }) },
        PasskeyOptionsSchema,
      ),

    finishPasskeyRegister: (
      challengeId: string,
      credential: Record<string, unknown>,
      label: string = 'Passkey',
    ): Promise<PasskeyCredential> =>
      request(
        '/api/auth/passkeys/register/verify',
        {
          method: 'POST',
          body: JSON.stringify({ challenge_id: challengeId, label, credential }),
        },
        PasskeyCredentialSchema,
      ),

    beginPasskeyLogin: (email?: string): Promise<PasskeyOptions> =>
      request(
        '/api/auth/passkeys/login/options',
        {
          method: 'POST',
          body: JSON.stringify({ email: email || null }),
        },
        PasskeyOptionsSchema,
      ),

    finishPasskeyLogin: async (
      challengeId: string,
      credential: Record<string, unknown>,
    ): Promise<AuthUser> => {
      const data = await request<{ user: unknown; expires_at: string }>(
        '/api/auth/passkeys/login/verify',
        {
          method: 'POST',
          body: JSON.stringify({ challenge_id: challengeId, credential }),
        },
      );
      return AuthUserSchema.parse(data.user ?? data);
    },

    // Ingestion & Library
    ingestVideo: async (body: IngestVideoRequest): Promise<IngestVideoResult> => {
      const res = await request<{
        video_id: string;
        transcript_id: string | null;
        deduplicated: boolean;
      }>('/api/videos/ingest', { method: 'POST', body: JSON.stringify(body) });
      const rawVideo = await request<JsonDict>(
        `/api/videos/${encodeURIComponent(res.video_id)}`,
        { method: 'GET' },
      );
      return {
        video_id: res.video_id,
        transcript_id: res.transcript_id ?? null,
        deduplicated: Boolean(res.deduplicated),
        video: mapVideoFromApi(rawVideo),
      };
    },

    demoSeedVideos: async (): Promise<Video[]> => {
      const rows = await request<JsonDict[]>('/api/videos/demo-seed', {
        method: 'POST',
      });
      return (rows ?? []).map(mapVideoFromApi);
    },

    listVideos: async (status?: string): Promise<Video[]> => {
      const rows = await request<JsonDict[]>(
        `/api/videos${status ? `?status=${encodeURIComponent(status)}` : ''}`,
        { method: 'GET' },
      );
      return (rows ?? []).map(mapVideoFromApi);
    },

    getVideo: async (videoId: string): Promise<Video> => {
      const row = await request<JsonDict>(
        `/api/videos/${encodeURIComponent(videoId)}`,
        { method: 'GET' },
      );
      return mapVideoFromApi(row);
    },

    updateVideoOverrides: async (
      videoId: string,
      overrides: Record<string, unknown>,
      quickPreset?: Record<string, unknown>,
    ): Promise<Video> => {
      const row = await request<JsonDict>(
        `/api/videos/${encodeURIComponent(videoId)}/overrides`,
        {
          method: 'PATCH',
          body: JSON.stringify({ overrides, quick_preset: quickPreset ?? null }),
        },
      );
      return mapVideoFromApi(row);
    },

    deleteVideo: async (videoId: string): Promise<{ ok: boolean }> => {
      await request<void>(`/api/videos/${encodeURIComponent(videoId)}`, {
        method: 'DELETE',
      });
      return { ok: true };
    },

    uploadVideoFile: async (
      file: File,
      meta: { title?: string; channel_name?: string } = {},
    ): Promise<Video> => {
      const form = new FormData();
      form.append('file', file);
      if (meta.title) form.append('title', meta.title);
      if (meta.channel_name) form.append('channel_name', meta.channel_name);
      const headers = new Headers({ Accept: 'application/json' });
      if (options.token) headers.set('Authorization', `Bearer ${options.token}`);
      const res = await fetchFn(`${normalizedBase}/api/videos/upload`, {
        method: 'POST',
        headers,
        body: form,
        credentials: 'include',
      });
      if (!res.ok) {
        let message = `Upload failed with status ${res.status}`;
        try {
          const payload = (await res.json()) as Record<string, unknown>;
          if (typeof payload.detail === 'string') message = payload.detail;
        } catch {
          // ignore
        }
        throw new KuralApiError(res.status, `HTTP_${res.status}`, message);
      }
      return mapVideoFromApi(await res.json());
    },

    uploadMediaForVideo: async (videoId: string, file: File): Promise<Video> => {
      const form = new FormData();
      form.append('file', file);
      const headers = new Headers({ Accept: 'application/json' });
      if (options.token) headers.set('Authorization', `Bearer ${options.token}`);
      const res = await fetchFn(
        `${normalizedBase}/api/videos/${encodeURIComponent(videoId)}/media`,
        {
          method: 'POST',
          headers,
          body: form,
          credentials: 'include',
        },
      );
      if (!res.ok) {
        let message = `Media upload failed with status ${res.status}`;
        try {
          const payload = (await res.json()) as Record<string, unknown>;
          if (typeof payload.detail === 'string') message = payload.detail;
        } catch {
          // ignore
        }
        throw new KuralApiError(res.status, `HTTP_${res.status}`, message);
      }
      return mapVideoFromApi(await res.json());
    },

    videoMediaUrl: (videoId: string): string =>
      `${normalizedBase}/api/videos/${encodeURIComponent(videoId)}/media`,

    // Transcripts, Search & Script Transforms
    getActiveTranscript: async (
      videoId: string,
      transcriptId?: string,
    ): Promise<Transcript> => {
      const qs = transcriptId ? `?transcript_id=${encodeURIComponent(transcriptId)}` : '';
      const row = await request<JsonDict>(
        `/api/videos/${encodeURIComponent(videoId)}/transcript${qs}`,
        { method: 'GET' },
      );
      return mapTranscriptFromApi(row);
    },

    transformScript: async (
      videoId: string,
      targetScript: Exclude<ScriptView, 'codemix'>,
    ): Promise<Transcript> => {
      const row = await request<JsonDict>(
        `/api/videos/${encodeURIComponent(videoId)}/transcript/transform`,
        { method: 'POST', body: JSON.stringify({ target_script: targetScript }) },
      );
      return mapTranscriptFromApi(row);
    },

    runAsr: async (
      videoId: string,
      body: {
        provider_chain?: string[];
        mode?: AsrMode;
        language_code?: string;
        keyterm_pack_id?: string | null;
        extra_keyterms?: string[];
        diarize?: boolean;
      } = {},
    ): Promise<{
      video_id: string;
      transcript: Transcript;
      cost_ledger_id?: string | null;
      metadata: Record<string, unknown>;
    }> => {
      const res = await request<{
        video_id: string;
        transcript: JsonDict;
        cost_ledger_id?: string | null;
        metadata?: Record<string, unknown>;
      }>(`/api/videos/${encodeURIComponent(videoId)}/asr`, {
        method: 'POST',
        body: JSON.stringify(body),
      });
      return {
        video_id: res.video_id,
        transcript: mapTranscriptFromApi(res.transcript),
        cost_ledger_id: res.cost_ledger_id ?? null,
        metadata: res.metadata ?? {},
      };
    },

    searchTranscripts: (
      q: string,
      videoId?: string,
    ): Promise<{ query: string; hits: Array<Record<string, unknown>> }> => {
      const params = new URLSearchParams({ q });
      if (videoId) params.set('video_id', videoId);
      return request(`/api/search?${params.toString()}`, { method: 'GET' });
    },

    // Summaries & Q&A
    listSummaries: (videoId: string): Promise<Summary[]> =>
      request(
        `/api/videos/${encodeURIComponent(videoId)}/summaries`,
        { method: 'GET' },
        z.array(SummarySchema),
      ),

    generateSummary: (
      videoId: string,
      body: { prompt_template_id?: string; llm_provider?: string; llm_model?: string },
    ): Promise<Summary> =>
      request(
        `/api/videos/${encodeURIComponent(videoId)}/summaries`,
        { method: 'POST', body: JSON.stringify(body) },
        SummarySchema,
      ),

    askQuestion: async (
      videoId: string,
      question: string,
      llmProvider?: string,
    ): Promise<QaAnswer> => {
      const raw = await request<JsonDict>(
        `/api/videos/${encodeURIComponent(videoId)}/qa`,
        {
          method: 'POST',
          body: JSON.stringify({ question, llm_provider: llmProvider ?? null }),
        },
      );
      const citations = Array.isArray(raw.citations)
        ? raw.citations.map((c) => {
            const ci = (c ?? {}) as JsonDict;
            return {
              start_ms: Number(ci.start_ms ?? 0),
              excerpt: String(ci.excerpt ?? ''),
            };
          })
        : [];
      return QaAnswerSchema.parse({
        id: String(raw.id ?? `qa_${Date.now()}`),
        question: String(raw.question ?? question),
        answer: String(raw.answer ?? raw.answer_md ?? ''),
        citations,
        llm_provider: String(raw.llm_provider ?? 'unknown'),
        llm_model: String(raw.llm_model ?? 'unknown'),
        cost_usd_micros: Number(raw.cost_usd_micros ?? 0),
        created_at:
          typeof raw.created_at === 'string'
            ? raw.created_at
            : new Date().toISOString(),
      });
    },

    // Layer 3 Config CRUD
    getGlobalConfig: async (): Promise<EffectiveVideoConfig> => {
      const data = await request<{ id: string; settings: unknown; updated_at: string }>(
        '/api/settings',
        { method: 'GET' },
      );
      return EffectiveVideoConfigSchema.parse(data.settings ?? {});
    },

    updateGlobalConfig: async (
      patch: Partial<EffectiveVideoConfig>,
    ): Promise<EffectiveVideoConfig> => {
      const data = await request<{ id: string; settings: unknown; updated_at: string }>(
        '/api/settings',
        { method: 'PATCH', body: JSON.stringify({ settings: patch }) },
      );
      return EffectiveVideoConfigSchema.parse(data.settings ?? {});
    },

    listDeviceModules: async (): Promise<DeviceModulesConfig[]> => {
      const rows = await request<JsonDict[]>('/api/devices/modules', {
        method: 'GET',
      });
      return (rows ?? []).map(mapDeviceModulesFromApi);
    },

    updateDeviceModules: async (
      profile: DeviceProfile,
      config: DeviceModulesConfig,
    ): Promise<DeviceModulesConfig> => {
      const enabledModules: Record<string, boolean> = {
        read: config.read,
        live_pace: config.live_pace,
        render_pace: config.render_pace,
        car_audio: config.car_audio,
        voice_accent: config.voice_accent,
        voice_lipsync: config.voice_lipsync,
        batch_queue: config.batch_queue,
      };
      const row = await request<JsonDict>(
        `/api/devices/${encodeURIComponent(profile)}/modules`,
        {
          method: 'PUT',
          body: JSON.stringify({
            enabled_modules: enabledModules,
            default_tab: config.default_tab,
            compact_density: config.compact_density,
          }),
        },
      );
      return mapDeviceModulesFromApi(row);
    },

    listChannelPresets: (): Promise<ChannelPreset[]> =>
      request('/api/presets', { method: 'GET' }, z.array(ChannelPresetSchema)),

    createChannelPreset: (
      preset: Partial<Omit<ChannelPreset, 'id' | 'is_builtin' | 'updated_at'>> & {
        name: string;
      },
    ): Promise<ChannelPreset> =>
      request(
        '/api/presets',
        { method: 'POST', body: JSON.stringify(preset) },
        ChannelPresetSchema,
      ),

    updateChannelPreset: (
      presetId: string,
      patch: Partial<Omit<ChannelPreset, 'id' | 'is_builtin' | 'updated_at'>>,
    ): Promise<ChannelPreset> =>
      request(
        `/api/presets/${encodeURIComponent(presetId)}`,
        { method: 'PATCH', body: JSON.stringify(patch) },
        ChannelPresetSchema,
      ),

    deleteChannelPreset: async (presetId: string): Promise<{ ok: boolean }> => {
      await request<void>(`/api/presets/${encodeURIComponent(presetId)}`, {
        method: 'DELETE',
      });
      return { ok: true };
    },

    listKeytermPacks: (): Promise<KeytermPack[]> =>
      request('/api/keyterm-packs', { method: 'GET' }, z.array(KeytermPackSchema)),

    createKeytermPack: (
      pack: Omit<KeytermPack, 'id' | 'updated_at'>,
    ): Promise<KeytermPack> =>
      request(
        '/api/keyterm-packs',
        { method: 'POST', body: JSON.stringify(pack) },
        KeytermPackSchema,
      ),

    updateKeytermPack: (
      packId: string,
      patch: Partial<Omit<KeytermPack, 'id' | 'updated_at'>>,
    ): Promise<KeytermPack> =>
      request(
        `/api/keyterm-packs/${encodeURIComponent(packId)}`,
        { method: 'PATCH', body: JSON.stringify(patch) },
        KeytermPackSchema,
      ),

    deleteKeytermPack: async (packId: string): Promise<{ ok: boolean }> => {
      await request<void>(`/api/keyterm-packs/${encodeURIComponent(packId)}`, {
        method: 'DELETE',
      });
      return { ok: true };
    },

    listPromptTemplates: (): Promise<PromptTemplate[]> =>
      request(
        '/api/prompt-templates',
        { method: 'GET' },
        z.array(PromptTemplateSchema),
      ),

    createPromptTemplate: (
      template: Omit<PromptTemplate, 'id' | 'updated_at'>,
    ): Promise<PromptTemplate> =>
      request(
        '/api/prompt-templates',
        { method: 'POST', body: JSON.stringify(template) },
        PromptTemplateSchema,
      ),

    updatePromptTemplate: (
      templateId: string,
      patch: Partial<Omit<PromptTemplate, 'id' | 'updated_at'>>,
    ): Promise<PromptTemplate> =>
      request(
        `/api/prompt-templates/${encodeURIComponent(templateId)}`,
        { method: 'PATCH', body: JSON.stringify(patch) },
        PromptTemplateSchema,
      ),

    deletePromptTemplate: async (templateId: string): Promise<{ ok: boolean }> => {
      await request<void>(`/api/prompt-templates/${encodeURIComponent(templateId)}`, {
        method: 'DELETE',
      });
      return { ok: true };
    },

    // Pacing & Renders
    estimatePacing: async (
      videoId: string,
      pacing: Partial<PacingConfig>,
    ): Promise<PacingEstimate> => {
      const data = await request<{ video_id: string; estimate: JsonDict }>(
        `/api/videos/${encodeURIComponent(videoId)}/pacing/estimate`,
        { method: 'POST', body: JSON.stringify({ pacing_overrides: pacing }) },
      );
      const est = data.estimate ?? {};
      const origMs = Number(est.orig_duration_ms ?? 0);
      const pacedMs = Number(est.paced_duration_ms ?? 0);
      const savedMs = Number(est.saved_ms ?? Math.max(0, origMs - pacedMs));
      return PacingEstimateSchema.parse({
        original_sec: Math.round(origMs / 1000),
        paced_sec: Math.round(pacedMs / 1000),
        saved_sec: Math.round(savedMs / 1000),
        saved_pct: Math.max(0, Math.min(90, Number(est.saved_pct ?? 0))),
        estimated_cost_micros: 0,
        compute_target: 'local_daemon',
      });
    },

    createRenderJob: (
      videoId: string,
      jobType: RenderJobType,
      opts: {
        compute_target?: 'local_daemon' | 'hetzner_cpu';
        in_rss_feed?: boolean;
        pacing_overrides?: Partial<PacingConfig>;
      } = {},
    ): Promise<RenderJob> =>
      request(
        `/api/videos/${encodeURIComponent(videoId)}/render`,
        {
          method: 'POST',
          body: JSON.stringify({
            job_type: jobType,
            compute_target: opts.compute_target ?? 'local_daemon',
            in_rss_feed: Boolean(opts.in_rss_feed ?? jobType === 'car_m4a'),
            pacing_overrides: opts.pacing_overrides ?? null,
          }),
        },
        RenderJobSchema,
      ),

    listRenderJobs: (videoId?: string): Promise<RenderJob[]> =>
      request(
        `/api/renders${videoId ? `?video_id=${encodeURIComponent(videoId)}` : ''}`,
        { method: 'GET' },
        z.array(RenderJobSchema),
      ),

    cancelRenderJob: (jobId: string): Promise<RenderJob> =>
      request(
        `/api/renders/${encodeURIComponent(jobId)}/cancel`,
        { method: 'POST' },
        RenderJobSchema,
      ),

    rotateRssToken: async (): Promise<{ rss_feed_url: string; rss_token: string }> => {
      const data = await request<{ rss_token: string; feed_url: string }>(
        '/api/auth/rss-token/rotate',
        { method: 'POST' },
      );
      return {
        rss_token: data.rss_token,
        rss_feed_url: data.feed_url.startsWith('http')
          ? data.feed_url
          : `${typeof window !== 'undefined' ? window.location.origin : 'https://kural.pragnyalabs.com'}${data.feed_url}`,
      };
    },

    // Batch Queues
    listBatchQueues: async (): Promise<BatchQueue[]> => {
      const rows = await request<JsonDict[]>('/api/queues', { method: 'GET' });
      return (rows ?? []).map(mapBatchQueueFromApi);
    },

    createBatchQueue: async (body: CreateBatchQueueRequest): Promise<BatchQueue> => {
      const row = await request<JsonDict>('/api/queues', {
        method: 'POST',
        body: JSON.stringify({
          name: body.name ?? 'New Batch Queue',
          source_type: body.source_type,
          source_url: body.source_url ?? null,
          urls: body.urls ?? (body.source_url ? [body.source_url] : []),
          preset_id: body.preset_id ?? null,
          pipeline_stages: body.pipeline_stages,
          concurrency: body.concurrency ?? 1,
          max_item_cost_micros: body.max_item_cost_micros,
          max_total_cost_micros: body.max_total_cost_micros,
        }),
      });
      return mapBatchQueueFromApi(row);
    },

    pauseBatchQueue: async (queueId: string): Promise<BatchQueue> => {
      const row = await request<JsonDict>(
        `/api/queues/${encodeURIComponent(queueId)}/pause`,
        { method: 'POST' },
      );
      return mapBatchQueueFromApi(row);
    },

    resumeBatchQueue: async (queueId: string): Promise<BatchQueue> => {
      const row = await request<JsonDict>(
        `/api/queues/${encodeURIComponent(queueId)}/resume`,
        { method: 'POST' },
      );
      return mapBatchQueueFromApi(row);
    },

    cancelBatchQueue: async (queueId: string): Promise<BatchQueue> => {
      const row = await request<JsonDict>(
        `/api/queues/${encodeURIComponent(queueId)}/cancel`,
        { method: 'POST' },
      );
      return mapBatchQueueFromApi(row);
    },

    retryBatchQueue: async (queueId: string): Promise<BatchQueue> => {
      const row = await request<JsonDict>(
        `/api/queues/${encodeURIComponent(queueId)}/retry-failed`,
        { method: 'POST' },
      );
      return mapBatchQueueFromApi(row);
    },

    // Voice Studio (Mandatory 30s Preview + Explicit Cost Confirm Gate)
    createVoicePreview: (
      body: CreateVoicePreviewRequest,
    ): Promise<VoicePreviewResult> =>
      request(
        '/api/voice/jobs/preview',
        { method: 'POST', body: JSON.stringify(body) },
        VoicePreviewResultSchema,
      ),

    confirmVoiceJob: (
      jobId: string,
      body: ConfirmVoiceJobRequest,
    ): Promise<VoiceJob> =>
      request(
        `/api/voice/jobs/${encodeURIComponent(jobId)}/confirm`,
        { method: 'POST', body: JSON.stringify(body) },
        VoiceJobSchema,
      ),

    listVoiceJobs: (videoId?: string): Promise<VoiceJob[]> =>
      request(
        `/api/voice/jobs${videoId ? `?video_id=${encodeURIComponent(videoId)}` : ''}`,
        { method: 'GET' },
        z.array(VoiceJobSchema),
      ),

    cancelVoiceJob: (jobId: string): Promise<VoiceJob> =>
      request(
        `/api/voice/jobs/${encodeURIComponent(jobId)}/cancel`,
        { method: 'POST' },
        VoiceJobSchema,
      ),

    // Cost Ledger & Health Probes
    getCostSummary: async (
      caps: { monthly_budget_micros?: number; daily_cap_micros?: number } = {},
    ): Promise<CostSummary> => {
      const raw = await request<JsonDict>('/api/cost/summary', { method: 'GET' });
      return CostSummarySchema.parse({
        month_spent_micros: Number(
          raw.month_spent_micros ?? raw.monthly_spent_micros ?? 0,
        ),
        monthly_budget_micros: Number(
          raw.monthly_budget_micros ?? caps.monthly_budget_micros ?? 15_000_000,
        ),
        today_spent_micros: Number(
          raw.today_spent_micros ?? raw.daily_spent_micros ?? 0,
        ),
        daily_cap_micros: Number(
          raw.daily_cap_micros ?? caps.daily_cap_micros ?? 3_000_000,
        ),
        by_category: (raw.by_category ?? raw.by_category_micros ?? {}) as Record<
          string,
          number
        >,
      });
    },

    listCostLedger: (limit: number = 50): Promise<CostLedgerEntry[]> =>
      request(
        `/api/cost/ledger?limit=${limit}`,
        { method: 'GET' },
        z.array(CostLedgerEntrySchema),
      ),

    probeHealth: (): Promise<{
      status: string;
      version?: string;
      dev_mode?: boolean;
      database?: string;
      online_daemons?: number;
      tools?: Array<{ name: string; available: boolean; detail?: string | null }>;
    }> => request('/api/health', { method: 'GET' }),

    probeLocalLlm: (
      target: 'ollama' | 'lmstudio' | 'apple_fm' | 'claude_cli',
    ): Promise<HealthProbeResult> =>
      request(
        `/api/health/llm/${encodeURIComponent(target)}`,
        { method: 'GET' },
        HealthProbeResultSchema,
      ),

    getDaemonStatus: (): Promise<DaemonStatus> =>
      request('/api/daemon/status', { method: 'GET' }, DaemonStatusSchema),

    createDaemonPairingToken: (): Promise<{
      token: string;
      expires_at: string;
      command: string;
    }> => request('/api/daemon/pair-token', { method: 'POST' }),

    // Exports (v1: Markdown, SRT, VTT, JSON — Obsidian & Kosha deferred past v1)
    renderMediaUrl: (jobId: string): string =>
      `${normalizedBase}/api/renders/${encodeURIComponent(jobId)}/media`,

    jobEventsUrl: (jobId: string): string =>
      `${normalizedBase}/api/events/jobs/${encodeURIComponent(jobId)}`,

    exportTranscriptUrl: (
      videoId: string,
      format: 'md' | 'srt' | 'vtt' | 'json',
    ): string =>
      `${normalizedBase}/api/videos/${encodeURIComponent(videoId)}/export?format=${format}`,
  };
}

export type KuralApiClient = ReturnType<typeof createKuralApiClient>;
export type { AsrMode };
