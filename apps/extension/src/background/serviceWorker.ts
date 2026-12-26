import type {
  ActiveVideoPayload,
  ExtensionConfig,
  ExtensionMessage,
  StudioHandoffResponse,
} from '../types';
import { DEFAULT_EXTENSION_CONFIG } from '../types';
import {
  buildHandoffPostBody,
  buildStudioHandoffUrl,
  probeOllamaEndpoint,
  resolveBackendRoute,
} from '../shared/routing';

const CONFIG_STORAGE_KEY = 'kural_extension_config_v1';

async function loadConfig(): Promise<ExtensionConfig> {
  const stored = await chrome.storage.local.get(CONFIG_STORAGE_KEY);
  const raw = stored[CONFIG_STORAGE_KEY] as Partial<ExtensionConfig> | undefined;
  return {
    ...DEFAULT_EXTENSION_CONFIG,
    ...raw,
    pacing: {
      ...DEFAULT_EXTENSION_CONFIG.pacing,
      ...(raw?.pacing ?? {}),
    },
  };
}

async function saveConfig(next: ExtensionConfig): Promise<ExtensionConfig> {
  const merged: ExtensionConfig = {
    ...DEFAULT_EXTENSION_CONFIG,
    ...next,
    pacing: {
      ...DEFAULT_EXTENSION_CONFIG.pacing,
      ...next.pacing,
    },
  };
  await chrome.storage.local.set({ [CONFIG_STORAGE_KEY]: merged });
  return merged;
}

function registerSidePanelBehavior(): void {
  if (chrome.sidePanel?.setPanelBehavior) {
    void chrome.sidePanel
      .setPanelBehavior({ openPanelOnActionClick: true })
      .catch(() => {
        // Ignore on browser builds without sidePanel behavior API.
      });
  }
}

registerSidePanelBehavior();

chrome.runtime.onInstalled.addListener(() => {
  registerSidePanelBehavior();
});

chrome.runtime.onStartup.addListener(() => {
  registerSidePanelBehavior();
});

/**
 * Hand off active YouTube/X video + captured captions to Kural Studio:
 * 1. Probe local M4 Pro daemon (`127.0.0.1:8742/api/health`) first; fall back to Cloud Studio.
 * 2. Attempt POST `/api/videos/ingest` with PAT Bearer auth (when present) or local daemon trust.
 * 3. Open Studio tab at `/app?videoId=...` or `/app?url=...&source=extension`.
 */
async function handleOpenInStudio(
  payload: ActiveVideoPayload
): Promise<StudioHandoffResponse> {
  const config = await loadConfig();
  const route = await resolveBackendRoute(config);

  let videoId: string | undefined;
  let syncedViaPost = false;

  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    Accept: 'application/json',
  };
  if (config.patToken.trim()) {
    headers.Authorization = `Bearer ${config.patToken.trim()}`;
  }

  // Only attempt POST handoff for real videos (never pollute user's library with sample demo data)
  if (!payload.isDemo && (route.daemonOnline || config.patToken.trim().length > 0)) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 3500);
    try {
      const res = await fetch(`${route.baseUrl}/api/videos/ingest`, {
        method: 'POST',
        headers,
        body: JSON.stringify(buildHandoffPostBody(payload)),
        signal: controller.signal,
      });
      if (res.ok) {
        syncedViaPost = true;
        const data = (await res.json()) as { id?: string; video_id?: string };
        videoId = data.id || data.video_id;
      }
    } catch {
      // Cleanly fall back to query-param deep link when backend ingest endpoint is unreachable.
    } finally {
      clearTimeout(timer);
    }
  }

  // Always open the Studio UI URL (cloud studio hosts `/app`, or local daemon web UI if online)
  const studioBaseUrl = route.daemonOnline ? route.daemonUrl : route.cloudUrl;
  const studioUrl = buildStudioHandoffUrl({
    studioBaseUrl,
    sourceUrl: payload.sourceUrl,
    videoId,
    currentTimeMs: payload.currentTimeMs,
  });

  await chrome.tabs.create({ url: studioUrl });

  return {
    ok: true,
    studioUrl,
    target: route.target,
    videoId,
    syncedViaPost,
  };
}

chrome.runtime.onMessage.addListener(
  (message: ExtensionMessage, _sender, sendResponse) => {
    if (!message || typeof message !== 'object') return false;

    switch (message.type) {
      case 'GET_CONFIG': {
        void loadConfig()
          .then((config) => sendResponse({ ok: true, config }))
          .catch((err) =>
            sendResponse({
              ok: false,
              error: err instanceof Error ? err.message : 'Failed to load config',
            })
          );
        return true;
      }

      case 'SAVE_CONFIG': {
        void saveConfig(message.config)
          .then((config) => sendResponse({ ok: true, config }))
          .catch((err) =>
            sendResponse({
              ok: false,
              error: err instanceof Error ? err.message : 'Failed to save config',
            })
          );
        return true;
      }

      case 'RESOLVE_BACKEND_ROUTE': {
        void loadConfig()
          .then((stored) =>
            resolveBackendRoute({
              localDaemonUrl: message.config?.localDaemonUrl ?? stored.localDaemonUrl,
              cloudStudioUrl: message.config?.cloudStudioUrl ?? stored.cloudStudioUrl,
            })
          )
          .then((route) => sendResponse({ ok: true, route }))
          .catch((err) =>
            sendResponse({
              ok: false,
              error: err instanceof Error ? err.message : 'Route probe failed',
            })
          );
        return true;
      }

      case 'OPEN_IN_STUDIO': {
        void handleOpenInStudio(message.payload)
          .then((result) => sendResponse(result))
          .catch((err) =>
            sendResponse({
              ok: false,
              studioUrl: DEFAULT_EXTENSION_CONFIG.cloudStudioUrl,
              target: 'cloud_studio',
              syncedViaPost: false,
              error: err instanceof Error ? err.message : 'Studio handoff failed',
            } satisfies StudioHandoffResponse)
          );
        return true;
      }

      case 'PROBE_OLLAMA': {
        void loadConfig()
          .then((config) =>
            probeOllamaEndpoint(message.ollamaUrl ?? config.ollamaUrl)
          )
          .then((probe) => sendResponse({ ok: true, probe }))
          .catch((err) =>
            sendResponse({
              ok: false,
              error: err instanceof Error ? err.message : 'Ollama probe failed',
            })
          );
        return true;
      }

      default:
        return false;
    }
  }
);
