import React, { useEffect, useState } from 'react';
import type {
  DaemonRouteResult,
  ExtensionConfig,
  OllamaProbeResult,
} from '../../types';
import { DEFAULT_EXTENSION_CONFIG, OLLAMA_CORS_COMMAND } from '../../types';
import { probeBackendRoute, probeOllamaFromPanel } from '../chromeBridge';

interface SettingsDrawerProps {
  open: boolean;
  config: ExtensionConfig;
  route: DaemonRouteResult | null;
  onClose: () => void;
  onSave: (next: ExtensionConfig) => Promise<void>;
  onRouteResolved: (route: DaemonRouteResult) => void;
}

export const SettingsDrawer: React.FC<SettingsDrawerProps> = ({
  open,
  config,
  route,
  onClose,
  onSave,
  onRouteResolved,
}) => {
  const [draft, setDraft] = useState<ExtensionConfig>(config);
  const [showPat, setShowPat] = useState(false);
  const [probingDaemon, setProbingDaemon] = useState(false);
  const [probingOllama, setProbingOllama] = useState(false);
  const [ollamaProbe, setOllamaProbe] = useState<OllamaProbeResult | null>(null);
  const [copiedCmd, setCopiedCmd] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setDraft(config);
  }, [config, open]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const handleProbeDaemon = async () => {
    setProbingDaemon(true);
    try {
      const result = await probeBackendRoute({
        localDaemonUrl: draft.localDaemonUrl,
        cloudStudioUrl: draft.cloudStudioUrl,
      });
      onRouteResolved(result);
    } finally {
      setProbingDaemon(false);
    }
  };

  const handleProbeOllama = async () => {
    setProbingOllama(true);
    try {
      const result = await probeOllamaFromPanel(draft.ollamaUrl);
      setOllamaProbe(result);
    } finally {
      setProbingOllama(false);
    }
  };

  const handleCopyOllamaCmd = async () => {
    try {
      await navigator.clipboard.writeText(OLLAMA_CORS_COMMAND);
      setCopiedCmd(true);
      setTimeout(() => setCopiedCmd(false), 1800);
    } catch {
      setCopiedCmd(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      await onSave(draft);
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <div className="drawer-backdrop" onClick={onClose} aria-hidden="true" />
      <aside
        className="settings-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="kuralSettingsHeading"
      >
        <div className="drawer-head">
          <strong id="kuralSettingsHeading" style={{ fontSize: 13.5 }}>
            Extension Settings
          </strong>
          <button
            type="button"
            className="head-icon-btn"
            onClick={onClose}
            aria-label="Close settings"
          >
            <svg
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
            >
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        </div>

        <div className="drawer-body">
          {/* Local Daemon Endpoint */}
          <div className="drawer-section">
            <label htmlFor="localDaemonInput" className="drawer-label">
              <span>Local Mac Daemon</span>
              {route && (
                <span className={`pill ${route.daemonOnline ? 'pill-jade' : ''}`}>
                  {route.daemonOnline
                    ? `Online (${route.latencyMs ?? 1}ms)`
                    : 'Offline · Cloud fallback'}
                </span>
              )}
            </label>
            <div className="input-row">
              <input
                id="localDaemonInput"
                type="url"
                className="field-input mono"
                value={draft.localDaemonUrl}
                onChange={(e) =>
                  setDraft((prev) => ({ ...prev, localDaemonUrl: e.target.value }))
                }
                placeholder="http://127.0.0.1:8742"
              />
              <button
                type="button"
                className="btn-outline"
                onClick={handleProbeDaemon}
                disabled={probingDaemon}
              >
                {probingDaemon ? '…' : 'Probe'}
              </button>
            </div>
            <span className="control-hint">
              Probed first via <code>/api/health</code> for $0 local Mac M4 Pro handoff.
            </span>
          </div>

          {/* Cloud Studio URL */}
          <div className="drawer-section">
            <label htmlFor="cloudStudioInput" className="drawer-label">
              <span>Cloud Studio URL</span>
            </label>
            <input
              id="cloudStudioInput"
              type="url"
              className="field-input mono"
              value={draft.cloudStudioUrl}
              onChange={(e) =>
                setDraft((prev) => ({ ...prev, cloudStudioUrl: e.target.value }))
              }
              placeholder="https://kural.pragnyalabs.com"
            />
          </div>

          {/* Personal Access Token (PAT) */}
          <div className="drawer-section">
            <label htmlFor="patTokenInput" className="drawer-label">
              <span>Studio PAT Token</span>
              <span className="control-hint">chrome.storage.local</span>
            </label>
            <div className="input-row">
              <input
                id="patTokenInput"
                type={showPat ? 'text' : 'password'}
                className="field-input mono"
                value={draft.patToken}
                onChange={(e) =>
                  setDraft((prev) => ({ ...prev, patToken: e.target.value }))
                }
                placeholder="kural_pat_…"
                autoComplete="off"
                spellCheck={false}
              />
              <button
                type="button"
                className="btn-outline"
                onClick={() => setShowPat((v) => !v)}
              >
                {showPat ? 'Hide' : 'Show'}
              </button>
            </div>
            <span className="control-hint">
              Mint a scoped PAT in <code>/app/settings</code> to authenticate Cloud Studio handoff.
            </span>
          </div>

          {/* Direct Local Ollama Endpoint */}
          <div className="drawer-section">
            <label htmlFor="ollamaUrlInput" className="drawer-label">
              <span>Direct Local Ollama ($0)</span>
              {ollamaProbe && (
                <span
                  className={`pill ${
                    ollamaProbe.status === 'connected'
                      ? 'pill-jade'
                      : ollamaProbe.status === 'cors_blocked'
                        ? 'pill-warn'
                        : ''
                  }`}
                >
                  {ollamaProbe.status === 'connected'
                    ? `Connected (${ollamaProbe.models.length})`
                    : ollamaProbe.status === 'cors_blocked'
                      ? 'CORS Blocked'
                      : 'Offline'}
                </span>
              )}
            </label>
            <div className="input-row">
              <input
                id="ollamaUrlInput"
                type="url"
                className="field-input mono"
                value={draft.ollamaUrl}
                onChange={(e) =>
                  setDraft((prev) => ({ ...prev, ollamaUrl: e.target.value }))
                }
                placeholder="http://127.0.0.1:11434"
              />
              <button
                type="button"
                className="btn-outline"
                onClick={handleProbeOllama}
                disabled={probingOllama}
              >
                {probingOllama ? '…' : 'Test'}
              </button>
            </div>

            {ollamaProbe?.status === 'connected' && ollamaProbe.models.length > 0 && (
              <div className="control-hint mono">
                Models: {ollamaProbe.models.slice(0, 4).join(', ')}
              </div>
            )}
            {ollamaProbe?.error && (
              <div className="control-hint" style={{ color: 'var(--warn)' }}>
                {ollamaProbe.error}
              </div>
            )}

            <div className="code-copy-box">
              <div className="drawer-label" style={{ fontSize: 11 }}>
                <span>macOS Ollama CORS setup</span>
                <button
                  type="button"
                  className="pill"
                  onClick={handleCopyOllamaCmd}
                >
                  {copiedCmd ? 'Copied' : 'Copy'}
                </button>
              </div>
              <code className="code-snippet mono">{OLLAMA_CORS_COMMAND}</code>
              <span className="control-hint">
                Restart Ollama after setting <code>OLLAMA_ORIGINS</code>, then click Test.
              </span>
            </div>
          </div>
        </div>

        <div className="drawer-footer">
          <button
            type="button"
            className="btn-outline"
            onClick={() =>
              setDraft({
                ...DEFAULT_EXTENSION_CONFIG,
                pacing: { ...draft.pacing },
              })
            }
          >
            Reset URLs
          </button>
          <button
            type="button"
            className="btn-primary"
            onClick={handleSave}
            disabled={saving}
          >
            {saving ? 'Saving…' : 'Save settings'}
          </button>
        </div>
      </aside>
    </>
  );
};
