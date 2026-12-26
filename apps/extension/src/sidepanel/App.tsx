import React, { useCallback, useEffect, useRef, useState } from 'react';
import type {
  ActiveVideoPayload,
  DaemonRouteResult,
  ExtensionConfig,
  ExtensionMessage,
  PacerState,
  PacingSettings,
  ScriptView,
  SummaryTemplateId,
} from '../types';
import { DEFAULT_EXTENSION_CONFIG, DEFAULT_PACING_SETTINGS } from '../types';
import { calculateTimeSaved } from '../shared/routing';
import { SAMPLE_DISCOURSES } from '../shared/sampleData';
import {
  fetchActiveTabContext,
  loadExtensionConfig,
  openVideoInStudio,
  persistExtensionConfig,
  probeBackendRoute,
  pushPacingToActiveTab,
  seekActiveTabVideo,
} from './chromeBridge';
import { ReadTab } from './components/ReadTab';
import { PaceTab } from './components/PaceTab';
import { SettingsDrawer } from './components/SettingsDrawer';

const INITIAL_PACER_STATE: PacerState = {
  enabled: false,
  mode: 'SPEECH',
  currentRate: 1.0,
  targetRate: 1.0,
  rms: 0,
  speechProb: 1,
  source: 'idle',
  currentTimeMs: 34000,
  durationMs: 5040000,
  paused: true,
  savedRatio: 0.36,
  taintReason: null,
};

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<'read' | 'pace'>('read');
  const [config, setConfig] = useState<ExtensionConfig>(DEFAULT_EXTENSION_CONFIG);
  const [route, setRoute] = useState<DaemonRouteResult | null>(null);
  const [liveVideo, setLiveVideo] = useState<ActiveVideoPayload | null>(null);
  const [sampleId, setSampleId] = useState<'dushyanth' | 'sarvapriyananda'>('dushyanth');
  const [script, setScript] = useState<ScriptView>('codemix');
  const [templateId, setTemplateId] = useState<SummaryTemplateId>('commentary');
  const [pacing, setPacing] = useState<PacingSettings>(DEFAULT_PACING_SETTINGS);
  const [pacerState, setPacerState] = useState<PacerState>(INITIAL_PACER_STATE);
  const [activeTimeMs, setActiveTimeMs] = useState<number>(34000);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [handingOff, setHandingOff] = useState(false);
  const activeTabIdRef = useRef<number | null>(null);
  const syncSeqRef = useRef(0);

  const displayedVideo: ActiveVideoPayload =
    liveVideo ?? SAMPLE_DISCOURSES[sampleId].payload;

  const syncFromActiveTab = useCallback(async () => {
    const reqId = ++syncSeqRef.current;
    const { tabId, payload, pacerState: livePacer } = await fetchActiveTabContext();
    if (reqId !== syncSeqRef.current) return;
    activeTabIdRef.current = tabId;
    setLiveVideo(payload);
    if (payload) {
      setActiveTimeMs(payload.currentTimeMs);
    } else {
      setActiveTimeMs(SAMPLE_DISCOURSES[sampleId].payload.currentTimeMs);
    }
    if (livePacer) {
      setPacerState(livePacer);
    }
  }, [sampleId]);

  // Initial load: config + backend route probe + active tab context
  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const loaded = await loadExtensionConfig();
      if (cancelled) return;
      setConfig(loaded);
      setScript(loaded.defaultScriptView);
      setTemplateId(loaded.defaultTemplateId);
      setPacing(loaded.pacing);

      const [resolvedRoute] = await Promise.all([
        probeBackendRoute(loaded),
        syncFromActiveTab(),
      ]);
      if (!cancelled) {
        setRoute(resolvedRoute);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [syncFromActiveTab]);

  // Listen to live pacer broadcasts & active tab changes
  useEffect(() => {
    if (typeof chrome === 'undefined' || !chrome.runtime?.onMessage) return;

    const onMessage = (
      msg: ExtensionMessage,
      sender: chrome.runtime.MessageSender
    ) => {
      if (msg?.type === 'PACER_STATE_UPDATE' && msg.state) {
        if (
          sender.tab?.id != null &&
          activeTabIdRef.current != null &&
          sender.tab.id !== activeTabIdRef.current
        ) {
          return;
        }
        setPacerState(msg.state);
        if (msg.state.currentTimeMs > 0) {
          setActiveTimeMs(msg.state.currentTimeMs);
        }
      }
    };

    const onTabActivated = () => {
      void syncFromActiveTab();
    };

    const onTabUpdated = (
      _tabId: number,
      changeInfo: { status?: string; url?: string }
    ) => {
      if (changeInfo.status === 'complete' || changeInfo.url) {
        void syncFromActiveTab();
      }
    };

    chrome.runtime.onMessage.addListener(onMessage);
    chrome.tabs?.onActivated?.addListener(onTabActivated);
    chrome.tabs?.onUpdated?.addListener(onTabUpdated);

    return () => {
      chrome.runtime.onMessage.removeListener(onMessage);
      chrome.tabs?.onActivated?.removeListener(onTabActivated);
      chrome.tabs?.onUpdated?.removeListener(onTabUpdated);
    };
  }, [syncFromActiveTab]);

  const handleSeek = async (timeMs: number) => {
    setActiveTimeMs(timeMs);
    if (!displayedVideo.isDemo) {
      await seekActiveTabVideo(timeMs);
    }
  };

  const handleUpdatePacing = async (patch: Partial<PacingSettings>) => {
    const nextPacing: PacingSettings = { ...pacing, ...patch };
    setPacing(nextPacing);

    const nextConfig: ExtensionConfig = { ...config, pacing: nextPacing };
    setConfig(nextConfig);
    void persistExtensionConfig(nextConfig);

    if (!displayedVideo.isDemo) {
      const updated = await pushPacingToActiveTab(nextPacing);
      if (updated) {
        setPacerState(updated);
      }
    } else {
      setPacerState((prev) => ({
        ...prev,
        enabled: nextPacing.enabled,
        mode: nextPacing.enabled ? 'SPEECH' : 'SPEECH',
        currentRate: nextPacing.enabled ? nextPacing.base_speed : 1.0,
        targetRate: nextPacing.enabled ? nextPacing.base_speed : 1.0,
      }));
    }
  };

  const handleSaveSettings = async (next: ExtensionConfig) => {
    const saved = await persistExtensionConfig(next);
    setConfig(saved);
    const resolved = await probeBackendRoute(saved);
    setRoute(resolved);
  };

  const handleOpenInStudio = async () => {
    setHandingOff(true);
    try {
      await openVideoInStudio(displayedVideo, config.cloudStudioUrl);
    } finally {
      setHandingOff(false);
    }
  };

  const handleSelectSample = (id: 'dushyanth' | 'sarvapriyananda') => {
    setSampleId(id);
    setActiveTimeMs(SAMPLE_DISCOURSES[id].payload.currentTimeMs);
  };

  const savings = calculateTimeSaved(
    displayedVideo.durationSec > 0 ? displayedVideo.durationSec : 5040,
    pacing,
    displayedVideo.segments
  );

  return (
    <div className="kural-panel">
      {/* Oxide Verdigris Top Bar */}
      <header className="ext-head">
        <div className="ext-brand">
          <div className="ext-brand-mark" aria-hidden="true">
            <svg
              width="15"
              height="15"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M12 2v20" />
              <path d="M6 7v10" />
              <path d="M18 7v10" />
              <path d="M2 10v4" />
              <path d="M22 10v4" />
            </svg>
          </div>
          <div className="ext-brand-text">
            <span className="ext-brand-title">Kural</span>
            <span className="ext-route-sub">
              <span
                className={`route-dot ${route?.daemonOnline ? 'local' : 'cloud'}`}
              />
              {route?.daemonOnline ? 'M4 Pro Local' : 'Cloud Studio'}
            </span>
          </div>
        </div>

        <div className="ext-head-actions">
          <button
            type="button"
            className="head-icon-btn"
            onClick={() => setSettingsOpen(true)}
            aria-label="Open extension settings"
            title="Settings (Daemon, PAT, Ollama)"
          >
            <svg
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.9"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <line x1="4" y1="21" x2="4" y2="14" />
              <line x1="4" y1="10" x2="4" y2="3" />
              <line x1="12" y1="21" x2="12" y2="12" />
              <line x1="12" y1="8" x2="12" y2="3" />
              <line x1="20" y1="21" x2="20" y2="16" />
              <line x1="20" y1="12" x2="20" y2="3" />
              <line x1="1" y1="14" x2="7" y2="14" />
              <line x1="9" y1="8" x2="15" y2="8" />
              <line x1="17" y1="16" x2="23" y2="16" />
            </svg>
          </button>

          <button
            type="button"
            className="studio-handoff-btn"
            onClick={handleOpenInStudio}
            disabled={handingOff}
          >
            {handingOff ? 'Opening…' : 'Open in Studio ↗'}
          </button>
        </div>
      </header>

      {/* Slim 2-Tab Navigation: Read & Pace ONLY */}
      <nav className="ext-tabs" role="tablist" aria-label="Kural side panel modes">
        <button
          type="button"
          role="tab"
          className="ext-tab"
          aria-selected={activeTab === 'read'}
          onClick={() => setActiveTab('read')}
        >
          Read
        </button>
        <button
          type="button"
          role="tab"
          className="ext-tab"
          aria-selected={activeTab === 'pace'}
          onClick={() => setActiveTab('pace')}
        >
          <span>Pace</span>
          <span className="tab-pill mono">$0</span>
        </button>
      </nav>

      {/* Main Content */}
      <main className="ext-body">
        {activeTab === 'read' ? (
          <ReadTab
            video={displayedVideo}
            sampleId={sampleId}
            onSelectSample={handleSelectSample}
            script={script}
            onChangeScript={(next) => {
              setScript(next);
              const updated = { ...config, defaultScriptView: next };
              setConfig(updated);
              void persistExtensionConfig(updated);
            }}
            templateId={templateId}
            onChangeTemplate={(next) => {
              setTemplateId(next);
              const updated = { ...config, defaultTemplateId: next };
              setConfig(updated);
              void persistExtensionConfig(updated);
            }}
            activeTimeMs={activeTimeMs}
            onSeek={handleSeek}
            onRefreshLive={() => void syncFromActiveTab()}
          />
        ) : (
          <PaceTab
            video={displayedVideo}
            settings={pacing}
            pacerState={pacerState}
            onUpdatePacing={(patch) => void handleUpdatePacing(patch)}
          />
        )}
      </main>

      {/* Calm Status Footer */}
      <footer className="ext-footer">
        <span
          style={{
            color: 'var(--jade)',
            fontWeight: 500,
            display: 'inline-flex',
            alignItems: 'center',
            gap: '8px',
          }}
        >
          {pacing.enabled ? (
            <>
              <span>Live Pace ON</span>
              <span className="mono">{pacerState.mode}</span>
            </>
          ) : (
            'Live browser VAD ($0)'
          )}
        </span>
        <span className="mono" style={{ fontWeight: 600 }}>
          {savings.originalLabel} → {savings.pacedLabel}
        </span>
      </footer>

      <SettingsDrawer
        open={settingsOpen}
        config={config}
        route={route}
        onClose={() => setSettingsOpen(false)}
        onSave={handleSaveSettings}
        onRouteResolved={setRoute}
      />
    </div>
  );
};
