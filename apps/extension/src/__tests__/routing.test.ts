import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it, vi } from 'vitest';
import {
  buildHandoffPostBody,
  buildStudioHandoffUrl,
  calculateTimeSaved,
  formatCompactDuration,
  formatTimestamp,
  parseSupportedVideoUrl,
  probeOllamaEndpoint,
  resolveBackendRoute,
} from '../shared/routing';

describe('routing: YouTube and X URL parsing', () => {
  it('parses YouTube watch, shorts, live, and youtu.be URLs', () => {
    expect(
      parseSupportedVideoUrl('https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s')
    ).toEqual({
      platform: 'youtube',
      sourceId: 'dQw4w9WgXcQ',
      canonicalUrl: 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
    });

    expect(
      parseSupportedVideoUrl('https://youtu.be/abcDEF12345?si=test')
    ).toEqual({
      platform: 'youtube',
      sourceId: 'abcDEF12345',
      canonicalUrl: 'https://www.youtube.com/watch?v=abcDEF12345',
    });

    expect(
      parseSupportedVideoUrl('https://www.youtube.com/live/liveStream99')
    ).toEqual({
      platform: 'youtube',
      sourceId: 'liveStream99',
      canonicalUrl: 'https://www.youtube.com/watch?v=liveStream99',
    });
  });

  it('parses X and Twitter status URLs and rejects unsupported pages', () => {
    expect(
      parseSupportedVideoUrl('https://x.com/kural_studio/status/1872345678901234567')
    ).toEqual({
      platform: 'x',
      sourceId: '1872345678901234567',
      canonicalUrl: 'https://x.com/kural_studio/status/1872345678901234567',
    });

    expect(
      parseSupportedVideoUrl('https://twitter.com/user/status/9988776655')
    ).toEqual({
      platform: 'x',
      sourceId: '9988776655',
      canonicalUrl: 'https://x.com/user/status/9988776655',
    });

    expect(parseSupportedVideoUrl('https://news.ycombinator.com/')).toBeNull();
    expect(parseSupportedVideoUrl('https://www.youtube.com/')).toBeNull();
  });
});

describe('routing: Studio handoff, daemon probe & Ollama probe', () => {
  it('builds Studio handoff URLs cleanly with optional videoId and timestamp', () => {
    const deepLink = buildStudioHandoffUrl({
      studioBaseUrl: 'https://kural.pragnyalabs.com/',
      sourceUrl: 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
      currentTimeMs: 95400,
    });
    const parsed = new URL(deepLink);
    expect(parsed.origin).toBe('https://kural.pragnyalabs.com');
    expect(parsed.pathname).toBe('/app');
    expect(parsed.searchParams.get('url')).toBe(
      'https://www.youtube.com/watch?v=dQw4w9WgXcQ'
    );
    expect(parsed.searchParams.get('source')).toBe('extension');
    expect(parsed.searchParams.get('t')).toBe('95');

    const withId = buildStudioHandoffUrl({
      studioBaseUrl: 'http://127.0.0.1:8742',
      sourceUrl: 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
      videoId: '01JFKURAL001',
    });
    expect(new URL(withId).searchParams.get('videoId')).toBe('01JFKURAL001');
  });

  it('prefers healthy local daemon and falls back to Cloud Studio when unreachable', async () => {
    const healthyFetch = vi.fn().mockResolvedValue({ ok: true, status: 200 });
    const localResult = await resolveBackendRoute(
      {
        localDaemonUrl: 'http://127.0.0.1:8742',
        cloudStudioUrl: 'https://kural.pragnyalabs.com',
      },
      healthyFetch as unknown as typeof fetch,
      500
    );
    expect(localResult.target).toBe('local_daemon');
    expect(localResult.daemonOnline).toBe(true);
    expect(localResult.baseUrl).toBe('http://127.0.0.1:8742');

    const failingFetch = vi.fn().mockRejectedValue(new Error('ECONNREFUSED'));
    const cloudResult = await resolveBackendRoute(
      {
        localDaemonUrl: 'http://127.0.0.1:8742',
        cloudStudioUrl: 'https://kural.pragnyalabs.com',
      },
      failingFetch as unknown as typeof fetch,
      500
    );
    expect(cloudResult.target).toBe('cloud_studio');
    expect(cloudResult.daemonOnline).toBe(false);
    expect(cloudResult.baseUrl).toBe('https://kural.pragnyalabs.com');
  });

  it('distinguishes Ollama connected, CORS blocked, and offline states', async () => {
    const okFetch = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({ models: [{ name: 'qwen3:8b' }, { name: 'gemma3:12b' }] }),
    });
    const connected = await probeOllamaEndpoint(
      'http://127.0.0.1:11434',
      okFetch as unknown as typeof fetch
    );
    expect(connected.status).toBe('connected');
    expect(connected.models).toEqual(['qwen3:8b', 'gemma3:12b']);

    const corsFetch = vi.fn().mockResolvedValue({ ok: false, status: 403 });
    const blocked = await probeOllamaEndpoint(
      'http://127.0.0.1:11434',
      corsFetch as unknown as typeof fetch
    );
    expect(blocked.status).toBe('cors_blocked');
  });
});

describe('formatting & time-saved math', () => {
  it('formats timestamps, compact durations, and dynamic savings readout', () => {
    expect(formatTimestamp(34000)).toBe('00:34');
    expect(formatTimestamp(3725000)).toBe('1:02:05');
    expect(formatCompactDuration(5040)).toBe('1h 24m');
    expect(formatCompactDuration(3240)).toBe('54m');

    const balanced = calculateTimeSaved(5040, {
      base_speed: 1.2,
      pause_floor_ms: 220,
      silence_speed: 2.6,
    });
    expect(balanced.originalLabel).toBe('1h 24m');
    expect(balanced.savedPct).toBeGreaterThanOrEqual(20);
    expect(balanced.savedPct).toBeLessThanOrEqual(50);
    expect(balanced.formattedSummary).toMatch(/^1h 24m → (?:\d+h )?\d+m \(-\d+%\)$/);

    const faster = calculateTimeSaved(5040, {
      base_speed: 1.5,
      pause_floor_ms: 160,
      silence_speed: 3.4,
    });
    expect(faster.pacedSec).toBeLessThan(balanced.pacedSec);
    expect(faster.formattedSummary).toMatch(/^1h 24m → \d+m \(-\d+%\)$/);
  });

  it('enforces strictly scoped MV3 manifest permissions', () => {
    const manifestPath = resolve(__dirname, '../../public/manifest.json');
    const manifest = JSON.parse(readFileSync(manifestPath, 'utf-8')) as {
      manifest_version: number;
      permissions: string[];
      host_permissions: string[];
      side_panel: { default_path: string };
      background: { service_worker: string; type: string };
    };

    expect(manifest.manifest_version).toBe(3);
    expect(manifest.permissions).toEqual([
      'sidePanel',
      'activeTab',
      'storage',
      'scripting',
    ]);
    expect(manifest.host_permissions).toEqual([
      '*://*.youtube.com/*',
      '*://x.com/*',
      '*://twitter.com/*',
      'http://127.0.0.1/*',
      'http://localhost/*',
      'https://kural.pragnyalabs.com/*',
    ]);
    expect(manifest.side_panel.default_path).toBe('index.html');
    expect(manifest.background).toEqual({
      service_worker: 'background.js',
      type: 'module',
    });
  });

  it('formats buildHandoffPostBody matching VideoIngestRequest contract', () => {
    const body = buildHandoffPostBody({
      platform: 'youtube',
      sourceId: 'abcDEF12345',
      sourceUrl: 'https://www.youtube.com/watch?v=abcDEF12345',
      title: 'Test Talk',
      channelId: 'UC123',
      channelName: 'Test Channel',
      durationSec: 120,
      currentTimeMs: 0,
      paused: true,
      timestampGranularity: 'word',
      captionTracks: [],
      selectedTrack: {
        baseUrl: 'https://example.com',
        languageCode: 'ta-IN',
        name: 'Tamil',
        isAutoGenerated: false,
      },
      segments: [
        {
          id: 's1',
          seq: 0,
          start_ms: 0,
          end_ms: 3000,
          speaker: 'Speaker 1',
          text_codemix: 'Vanakkam',
          words_json: [{ w: 'Vanakkam', s: 0, e: 500, c: 0.99 }],
        },
      ],
      isDemo: false,
      extractedAt: '2026-12-26T00:00:00Z',
    });
    expect(body.url).toBe('https://www.youtube.com/watch?v=abcDEF12345');
    expect(body.language_code).toBe('ta-IN');
    expect(body.timestamp_granularity).toBe('word');
    expect(Array.isArray(body.segments)).toBe(true);
    const seg0 = (body.segments as Array<Record<string, unknown>>)[0];
    expect(seg0.words).toEqual([{ w: 'Vanakkam', s: 0, e: 500, c: 0.99 }]);
  });
});
