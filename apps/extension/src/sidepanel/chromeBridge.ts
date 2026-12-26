import type {
  ActiveVideoPayload,
  DaemonRouteResult,
  ExtensionConfig,
  ExtensionMessage,
  OllamaProbeResult,
  PacerState,
  PacingSettings,
  StudioHandoffResponse,
} from '../types';
import { DEFAULT_EXTENSION_CONFIG } from '../types';
import {
  buildStudioHandoffUrl,
  probeOllamaEndpoint,
  resolveBackendRoute,
} from '../shared/routing';

function hasChromeRuntime(): boolean {
  return typeof chrome !== 'undefined' && Boolean(chrome.runtime?.sendMessage);
}

function hasChromeTabs(): boolean {
  return typeof chrome !== 'undefined' && Boolean(chrome.tabs?.query);
}

async function getActiveTabId(): Promise<number | null> {
  if (!hasChromeTabs()) return null;
  const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
  return tabs[0]?.id ?? null;
}

export async function fetchActiveTabContext(): Promise<{
  tabId: number | null;
  payload: ActiveVideoPayload | null;
  pacerState: PacerState | null;
}> {
  const tabId = await getActiveTabId();
  if (tabId === null) {
    return { tabId: null, payload: null, pacerState: null };
  }

  try {
    const res = (await chrome.tabs.sendMessage(tabId, {
      type: 'GET_VIDEO_CONTEXT',
    } satisfies ExtensionMessage)) as
      | { ok: boolean; payload?: ActiveVideoPayload | null; pacerState?: PacerState | null }
      | undefined;
    if (res?.ok) {
      return {
        tabId,
        payload: res.payload ?? null,
        pacerState: res.pacerState ?? null,
      };
    }
  } catch {
    // Active tab is not a YouTube/X page or content script isn't injected there.
  }

  return { tabId, payload: null, pacerState: null };
}

export async function seekActiveTabVideo(timeMs: number): Promise<boolean> {
  const tabId = await getActiveTabId();
  if (tabId === null) return false;

  try {
    const res = (await chrome.tabs.sendMessage(tabId, {
      type: 'SEEK_VIDEO',
      timeMs,
    } satisfies ExtensionMessage)) as { ok?: boolean } | undefined;
    return Boolean(res?.ok);
  } catch {
    return false;
  }
}

export async function pushPacingToActiveTab(
  settings: Partial<PacingSettings>
): Promise<PacerState | null> {
  const tabId = await getActiveTabId();
  if (tabId === null) return null;

  try {
    const res = (await chrome.tabs.sendMessage(tabId, {
      type: 'SET_PACING',
      settings,
    } satisfies ExtensionMessage)) as { ok?: boolean; state?: PacerState } | undefined;
    return res?.ok && res.state ? res.state : null;
  } catch {
    return null;
  }
}

export async function loadExtensionConfig(): Promise<ExtensionConfig> {
  if (!hasChromeRuntime()) {
    return { ...DEFAULT_EXTENSION_CONFIG, pacing: { ...DEFAULT_EXTENSION_CONFIG.pacing } };
  }
  try {
    const res = (await chrome.runtime.sendMessage({
      type: 'GET_CONFIG',
    } satisfies ExtensionMessage)) as { ok?: boolean; config?: ExtensionConfig } | undefined;
    if (res?.ok && res.config) return res.config;
  } catch {
    // Fall back to defaults
  }
  return { ...DEFAULT_EXTENSION_CONFIG, pacing: { ...DEFAULT_EXTENSION_CONFIG.pacing } };
}

export async function persistExtensionConfig(
  config: ExtensionConfig
): Promise<ExtensionConfig> {
  if (!hasChromeRuntime()) return config;
  try {
    const res = (await chrome.runtime.sendMessage({
      type: 'SAVE_CONFIG',
      config,
    } satisfies ExtensionMessage)) as { ok?: boolean; config?: ExtensionConfig } | undefined;
    if (res?.ok && res.config) return res.config;
  } catch {
    // Ignore storage fallback in standalone preview
  }
  return config;
}

export async function probeBackendRoute(
  config?: Partial<ExtensionConfig>
): Promise<DaemonRouteResult> {
  if (hasChromeRuntime()) {
    try {
      const res = (await chrome.runtime.sendMessage({
        type: 'RESOLVE_BACKEND_ROUTE',
        config,
      } satisfies ExtensionMessage)) as { ok?: boolean; route?: DaemonRouteResult } | undefined;
      if (res?.ok && res.route) return res.route;
    } catch {
      // Fall through to direct check
    }
  }
  return resolveBackendRoute({
    localDaemonUrl: config?.localDaemonUrl ?? DEFAULT_EXTENSION_CONFIG.localDaemonUrl,
    cloudStudioUrl: config?.cloudStudioUrl ?? DEFAULT_EXTENSION_CONFIG.cloudStudioUrl,
  });
}

export async function probeOllamaFromPanel(ollamaUrl: string): Promise<OllamaProbeResult> {
  if (hasChromeRuntime()) {
    try {
      const res = (await chrome.runtime.sendMessage({
        type: 'PROBE_OLLAMA',
        ollamaUrl,
      } satisfies ExtensionMessage)) as { ok?: boolean; probe?: OllamaProbeResult } | undefined;
      if (res?.ok && res.probe) return res.probe;
    } catch {
      // Fall through to direct fetch
    }
  }
  return probeOllamaEndpoint(ollamaUrl);
}

export async function openVideoInStudio(
  payload: ActiveVideoPayload,
  fallbackCloudUrl: string
): Promise<StudioHandoffResponse> {
  if (hasChromeRuntime()) {
    try {
      const res = (await chrome.runtime.sendMessage({
        type: 'OPEN_IN_STUDIO',
        payload,
      } satisfies ExtensionMessage)) as StudioHandoffResponse | undefined;
      if (res) return res;
    } catch {
      // Fall back to opening deep link directly
    }
  }

  const studioUrl = buildStudioHandoffUrl({
    studioBaseUrl: fallbackCloudUrl,
    sourceUrl: payload.sourceUrl,
    currentTimeMs: payload.currentTimeMs,
  });
  window.open(studioUrl, '_blank', 'noopener,noreferrer');
  return {
    ok: true,
    studioUrl,
    target: 'cloud_studio',
    syncedViaPost: false,
  };
}
