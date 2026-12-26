import type {
  ActiveVideoPayload,
  DaemonRouteResult,
  ExtensionConfig,
  OllamaProbeResult,
  PacingSettings,
  SourcePlatform,
  TranscriptSegment,
} from '../types';
import { DEFAULT_EXTENSION_CONFIG } from '../types';

export interface ParsedVideoUrl {
  platform: SourcePlatform;
  sourceId: string;
  canonicalUrl: string;
}

/**
 * Normalize a base URL by removing trailing slashes.
 */
export function normalizeBaseUrl(raw: string, fallback: string): string {
  const trimmed = (raw || '').trim();
  if (!trimmed) return fallback;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return fallback;
    }
    return parsed.toString().replace(/\/+$/, '');
  } catch {
    return fallback;
  }
}

/**
 * Identify whether a tab URL is a supported YouTube or X / Twitter video page.
 */
export function parseSupportedVideoUrl(rawUrl: string): ParsedVideoUrl | null {
  if (!rawUrl) return null;
  let url: URL;
  try {
    url = new URL(rawUrl);
  } catch {
    return null;
  }

  const host = url.hostname.toLowerCase();

  // YouTube watch, shorts, live, and youtu.be share links
  if (
    host === 'youtube.com' ||
    host === 'www.youtube.com' ||
    host === 'm.youtube.com' ||
    host === 'music.youtube.com'
  ) {
    if (url.pathname === '/watch') {
      const id = url.searchParams.get('v')?.trim();
      if (id && /^[A-Za-z0-9_-]{6,20}$/.test(id)) {
        return {
          platform: 'youtube',
          sourceId: id,
          canonicalUrl: `https://www.youtube.com/watch?v=${id}`,
        };
      }
    }
    const shortsOrLive = url.pathname.match(/^\/(shorts|live|embed)\/([A-Za-z0-9_-]{6,20})/);
    if (shortsOrLive?.[2]) {
      const id = shortsOrLive[2];
      return {
        platform: 'youtube',
        sourceId: id,
        canonicalUrl: `https://www.youtube.com/watch?v=${id}`,
      };
    }
    return null;
  }

  if (host === 'youtu.be') {
    const id = url.pathname.replace(/^\/+/, '').split('/')[0];
    if (id && /^[A-Za-z0-9_-]{6,20}$/.test(id)) {
      return {
        platform: 'youtube',
        sourceId: id,
        canonicalUrl: `https://www.youtube.com/watch?v=${id}`,
      };
    }
    return null;
  }

  // X / Twitter status pages
  if (
    host === 'x.com' ||
    host === 'www.x.com' ||
    host === 'mobile.x.com' ||
    host === 'twitter.com' ||
    host === 'www.twitter.com' ||
    host === 'mobile.twitter.com'
  ) {
    const statusMatch = url.pathname.match(/^\/([^/]+)\/status\/(\d+)/);
    if (statusMatch?.[2]) {
      const handle = statusMatch[1];
      const tweetId = statusMatch[2];
      return {
        platform: 'x',
        sourceId: tweetId,
        canonicalUrl: `https://x.com/${handle}/status/${tweetId}`,
      };
    }
  }

  return null;
}

/**
 * Build the "Open in Studio ↗" handoff URL.
 * Always targets `/app` on the resolved Studio host (local or kural.pragnyalabs.com),
 * carrying either the created videoId or a clean `?url=...&source=extension` deep link.
 */
export function buildStudioHandoffUrl(options: {
  studioBaseUrl: string;
  sourceUrl: string;
  videoId?: string;
  currentTimeMs?: number;
}): string {
  const base = normalizeBaseUrl(
    options.studioBaseUrl,
    DEFAULT_EXTENSION_CONFIG.cloudStudioUrl
  );
  const target = new URL('/app', `${base}/`);
  if (options.videoId) {
    target.searchParams.set('videoId', options.videoId);
  }
  if (options.sourceUrl) {
    target.searchParams.set('url', options.sourceUrl);
  }
  target.searchParams.set('source', 'extension');
  if (options.currentTimeMs && options.currentTimeMs > 0) {
    target.searchParams.set('t', String(Math.floor(options.currentTimeMs / 1000)));
  }
  return target.toString();
}

/**
 * Probe local Mac M4 Pro daemon (`http://127.0.0.1:8742/api/health`) first with
 * a fast timeout; fall back cleanly to Kural Cloud (`https://kural.pragnyalabs.com`).
 */
export async function resolveBackendRoute(
  config: Pick<ExtensionConfig, 'localDaemonUrl' | 'cloudStudioUrl'>,
  fetchImpl: typeof fetch = fetch,
  timeoutMs = 1200
): Promise<DaemonRouteResult> {
  const daemonUrl = normalizeBaseUrl(
    config.localDaemonUrl,
    DEFAULT_EXTENSION_CONFIG.localDaemonUrl
  );
  const cloudUrl = normalizeBaseUrl(
    config.cloudStudioUrl,
    DEFAULT_EXTENSION_CONFIG.cloudStudioUrl
  );

  const startedAt = Date.now();
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const res = await fetchImpl(`${daemonUrl}/api/health`, {
      method: 'GET',
      signal: controller.signal,
      headers: { Accept: 'application/json' },
    });
    if (res.ok) {
      return {
        target: 'local_daemon',
        baseUrl: daemonUrl,
        daemonOnline: true,
        daemonUrl,
        cloudUrl,
        latencyMs: Math.max(1, Date.now() - startedAt),
      };
    }
  } catch {
    // Local daemon unreachable or timed out; fall through to cloud studio.
  } finally {
    clearTimeout(timer);
  }

  return {
    target: 'cloud_studio',
    baseUrl: cloudUrl,
    daemonOnline: false,
    daemonUrl,
    cloudUrl,
  };
}

/**
 * Probe a direct local Ollama instance (`GET /api/tags`) and surface CORS issues clearly.
 */
export async function probeOllamaEndpoint(
  rawOllamaUrl: string,
  fetchImpl: typeof fetch = fetch,
  timeoutMs = 2000
): Promise<OllamaProbeResult> {
  const url = normalizeBaseUrl(rawOllamaUrl, DEFAULT_EXTENSION_CONFIG.ollamaUrl);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const res = await fetchImpl(`${url}/api/tags`, {
      method: 'GET',
      signal: controller.signal,
      headers: { Accept: 'application/json' },
    });

    if (res.status === 403) {
      return {
        status: 'cors_blocked',
        url,
        models: [],
        error: 'Ollama rejected the extension origin (HTTP 403). Run OLLAMA_ORIGINS command below.',
      };
    }

    if (!res.ok) {
      return {
        status: 'offline',
        url,
        models: [],
        error: `HTTP ${res.status}`,
      };
    }

    const data = (await res.json()) as { models?: Array<{ name?: string }> };
    const models = (data.models ?? [])
      .map((m) => m.name)
      .filter((name): name is string => typeof name === 'string' && name.length > 0);

    return {
      status: 'connected',
      url,
      models,
    };
  } catch (err) {
    const message = err instanceof Error ? err.message : String(err);
    const maybeCors =
      /cors|failed to fetch|networkerror/i.test(message) &&
      !/abort|timeout/i.test(message);
    return {
      status: maybeCors ? 'cors_blocked' : 'offline',
      url,
      models: [],
      error: maybeCors
        ? 'Blocked by CORS or Ollama not running. Check OLLAMA_ORIGINS and restart Ollama.'
        : 'Ollama did not respond before timeout.',
    };
  } finally {
    clearTimeout(timer);
  }
}

/**
 * Format milliseconds into `MM:SS` or `H:MM:SS` for tabular display.
 */
export function formatTimestamp(ms: number): string {
  const totalSec = Math.max(0, Math.floor(ms / 1000));
  const hours = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  if (hours > 0) {
    return `${hours}:${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
  }
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

/**
 * Format seconds into compact duration strings like `1h 24m`, `54m`, or `4m 12s`.
 */
export function formatCompactDuration(totalSec: number): string {
  const safeSec = Math.max(0, Math.round(totalSec));
  if (safeSec < 60) {
    return `${safeSec}s`;
  }
  const totalMins = Math.round(safeSec / 60);
  if (safeSec < 300) {
    const m = Math.floor(safeSec / 60);
    const s = safeSec % 60;
    return s > 0 ? `${m}m ${s}s` : `${m}m`;
  }
  const hours = Math.floor(totalMins / 60);
  const mins = totalMins % 60;
  if (hours > 0) {
    return mins > 0 ? `${hours}h ${mins}m` : `${hours}h`;
  }
  return `${mins}m`;
}

export interface TimeSavedSummary {
  originalSec: number;
  pacedSec: number;
  savedSec: number;
  savedPct: number;
  originalLabel: string;
  pacedLabel: string;
  formattedSummary: string;
}

/**
 * Compute dynamic time-saved readout (`1h 24m → 54m (-36%)`) from pacing sliders
 * and optional transcript segment silence density.
 */
export function calculateTimeSaved(
  durationSec: number,
  pacing: Pick<PacingSettings, 'base_speed' | 'pause_floor_ms' | 'silence_speed'>,
  segments?: TranscriptSegment[]
): TimeSavedSummary {
  const safeDur = Math.max(1, durationSec);
  const baseSpeed = Math.min(1.75, Math.max(0.85, pacing.base_speed));
  const silenceSpeed = Math.min(4.0, Math.max(1.5, pacing.silence_speed));
  const pauseFloorSec = Math.min(0.5, Math.max(0.15, pacing.pause_floor_ms / 1000));

  // Estimate excess silence ratio from real transcript gaps when available,
  // otherwise use a measured discourse baseline (~24% pause/breath time).
  let excessSilenceRatio = 0.24;
  let breathRatio = 0.06;

  if (segments && segments.length >= 4 && safeDur >= 30) {
    let excessGapMs = 0;
    let breathGapMs = 0;
    let coveredMs = 0;
    for (let i = 0; i < segments.length; i += 1) {
      const seg = segments[i];
      coveredMs += Math.max(0, seg.end_ms - seg.start_ms);
      if (i > 0) {
        const gapMs = Math.max(0, seg.start_ms - segments[i - 1].end_ms);
        if (gapMs > pacing.pause_floor_ms) {
          excessGapMs += gapMs - pacing.pause_floor_ms;
          breathGapMs += pacing.pause_floor_ms;
        } else {
          breathGapMs += gapMs;
        }
      }
    }
    const spanMs = Math.max(
      1,
      segments[segments.length - 1].end_ms - segments[0].start_ms
    );
    if (spanMs >= 15000 && coveredMs > 0) {
      const measuredExcess = excessGapMs / spanMs;
      // Blend slightly with discourse baseline when captions have tight cue boundaries
      excessSilenceRatio = Math.min(0.42, Math.max(0.10, measuredExcess > 0.04 ? measuredExcess : 0.22));
      breathRatio = Math.min(0.14, Math.max(0.03, breathGapMs / spanMs));
    }
  }

  // Tighter pause floor trims more silence; wider pause floor preserves more breath.
  const floorAdjustment = (0.25 - pauseFloorSec) * 0.35;
  const effectiveSilenceRatio = Math.min(0.45, Math.max(0.08, excessSilenceRatio + floorAdjustment));
  const effectiveSpeechRatio = Math.max(0.45, 1 - effectiveSilenceRatio - breathRatio);

  const effectiveTimeRatio =
    (effectiveSpeechRatio + breathRatio) / baseSpeed +
    effectiveSilenceRatio / silenceSpeed;

  const pacedSec = Math.max(1, Math.min(safeDur, Math.round(safeDur * effectiveTimeRatio)));
  const savedSec = Math.max(0, safeDur - pacedSec);
  const savedPct = Math.max(0, Math.min(65, Math.round((savedSec / safeDur) * 100)));

  const originalLabel = formatCompactDuration(safeDur);
  const pacedLabel = formatCompactDuration(pacedSec);
  const formattedSummary =
    savedPct > 0
      ? `${originalLabel} → ${pacedLabel} (-${savedPct}%)`
      : `${originalLabel} → ${pacedLabel} (0%)`;

  return {
    originalSec: safeDur,
    pacedSec,
    savedSec,
    savedPct,
    originalLabel,
    pacedLabel,
    formattedSummary,
  };
}

/**
 * Prepare a lightweight JSON payload to POST to the Studio ingest endpoint.
 */
export function buildHandoffPostBody(payload: ActiveVideoPayload): Record<string, unknown> {
  return {
    url: payload.sourceUrl,
    title: payload.title,
    channel_id: payload.channelId ?? null,
    channel_name: payload.channelName,
    duration_sec: payload.durationSec,
    timestamp_granularity: payload.timestampGranularity,
    language_code: payload.selectedTrack?.languageCode ?? null,
    segments: payload.segments.map((seg) => ({
      seq: seg.seq,
      start_ms: seg.start_ms,
      end_ms: seg.end_ms,
      speaker: seg.speaker ?? null,
      text_codemix: seg.text_codemix,
      words: seg.words_json ?? null,
    })),
  };
}
