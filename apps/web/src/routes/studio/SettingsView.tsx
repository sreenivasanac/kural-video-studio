import { useState } from 'react';
import { Switch } from '@base-ui/react/switch';
import {
  Check,
  Copy,
  Fingerprint,
  Key,
  Plus,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Wifi,
  X,
} from 'lucide-react';
import {
  formatMicrosUsd,
  type ChannelPreset,
  type ComputePolicy,
  type CostLedgerEntry,
  type CostSummary,
  type DaemonStatus,
  type DeviceModulesConfig,
  type DeviceProfile,
  type EffectiveVideoConfig,
  type HealthProbeResult,
  type KeytermPack,
  type PasskeyCredential,
  type PersonalAccessToken,
  type PromptTemplate,
} from '@kural/shared-types';

const OLLAMA_CORS_CMD =
  'launchctl setenv OLLAMA_ORIGINS "chrome-extension://*,https://kural.pragnyalabs.com,http://localhost:*"';

export interface SettingsViewProps {
  activeDeviceProfile: DeviceProfile;
  deviceModules: DeviceModulesConfig[];
  onToggleDeviceModule: (
    profile: DeviceProfile,
    key: keyof Pick<
      DeviceModulesConfig,
      'read' | 'live_pace' | 'render_pace' | 'car_audio' | 'voice_accent' | 'voice_lipsync' | 'batch_queue'
    >,
    checked: boolean,
  ) => void;
  presets: ChannelPreset[];
  onAddPreset: (name: string, handle: string) => void;
  onDeletePreset: (id: string) => void;
  keytermPacks: KeytermPack[];
  onAddKeytermToPack: (packId: string, term: string) => void;
  onRemoveKeytermFromPack: (packId: string, term: string) => void;
  templates: PromptTemplate[];
  onUpdateTemplate: (template: PromptTemplate) => void;
  config: EffectiveVideoConfig;
  onConfigChange: (next: EffectiveVideoConfig) => void;
  daemonStatus: DaemonStatus;
  costSummary: CostSummary;
  costLedger: CostLedgerEntry[];
  pats: PersonalAccessToken[];
  onCreatePat: (label: string) => void;
  onRevokePat: (id: string) => void;
  passkeys?: PasskeyCredential[];
  passkeyBusy?: boolean;
  passkeyNotice?: string | null;
  onRegisterPasskey?: (label: string) => void;
  onDeletePasskey?: (id: string) => void;
  onMintPairToken?: () => Promise<string>;
  onProbeLocalLlm: (
    target: 'ollama' | 'lmstudio' | 'apple_fm' | 'claude_cli',
  ) => Promise<HealthProbeResult>;
}

export function SettingsView({
  activeDeviceProfile,
  deviceModules,
  onToggleDeviceModule,
  presets,
  onAddPreset,
  onDeletePreset,
  keytermPacks,
  onAddKeytermToPack,
  onRemoveKeytermFromPack,
  templates,
  onUpdateTemplate,
  config,
  onConfigChange,
  daemonStatus,
  costSummary,
  costLedger,
  pats,
  onCreatePat,
  onRevokePat,
  passkeys = [],
  passkeyBusy = false,
  passkeyNotice = null,
  onRegisterPasskey,
  onDeletePasskey,
  onMintPairToken,
  onProbeLocalLlm,
}: SettingsViewProps) {
  const [selectedProfile, setSelectedProfile] = useState<DeviceProfile>(activeDeviceProfile);
  const [newPresetName, setNewPresetName] = useState('');
  const [newPresetHandle, setNewPresetHandle] = useState('');
  const [termDrafts, setTermDrafts] = useState<Record<string, string>>({});
  const [editingTplId, setEditingTplId] = useState<string>(templates[0]?.id ?? '');
  const [copiedOllama, setCopiedOllama] = useState(false);
  const [probes, setProbes] = useState<Record<string, HealthProbeResult>>({});
  const [probingTarget, setProbingTarget] = useState<string | null>(null);
  const [patLabel, setPatLabel] = useState('');
  const [passkeyLabel, setPasskeyLabel] = useState('');
  const [pairCmd, setPairCmd] = useState<string | null>(null);

  const profileConfig: DeviceModulesConfig =
    deviceModules.find((d) => d.device_profile === selectedProfile) ??
    deviceModules[0] ?? {
      device_profile: selectedProfile,
      read: true,
      live_pace: true,
      render_pace: true,
      car_audio: true,
      voice_accent: false,
      voice_lipsync: false,
      batch_queue: true,
      default_tab: 'read',
      compact_density: false,
    };

  const activeTemplate =
    templates.find((t) => t.id === editingTplId) ?? templates[0];

  const monthPct =
    costSummary.monthly_budget_micros > 0
      ? Math.min(
          100,
          Math.round(
            (costSummary.month_spent_micros / costSummary.monthly_budget_micros) * 100,
          ),
        )
      : 0;

  async function copyOllamaCommand() {
    try {
      await navigator.clipboard.writeText(OLLAMA_CORS_CMD);
    } catch {
      // Clipboard may be unavailable in headless tests
    }
    setCopiedOllama(true);
    window.setTimeout(() => setCopiedOllama(false), 1800);
  }

  async function runProbe(target: 'ollama' | 'lmstudio' | 'apple_fm' | 'claude_cli') {
    setProbingTarget(target);
    try {
      const res = await onProbeLocalLlm(target);
      setProbes((prev) => ({ ...prev, [target]: res }));
    } finally {
      setProbingTarget(null);
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
      {/* 1. Per-Device Module Visibility */}
      <section className="kural-panel" aria-labelledby="settings-modules-heading">
        <div className="kural-panel-head">
          <h2 id="settings-modules-heading" className="kural-panel-title">
            Per-Device Workspace Modules
          </h2>
          <div className="kural-seg-group" role="group" aria-label="Device profile selector">
            {(
              [
                { id: 'web_desktop', label: 'Web Desktop' },
                { id: 'pwa_mobile', label: 'Mobile PWA' },
                { id: 'extension_desktop', label: 'Extension' },
              ] as const
            ).map((p) => (
              <button
                key={p.id}
                type="button"
                className="kural-seg-btn"
                aria-pressed={selectedProfile === p.id}
                onClick={() => setSelectedProfile(p.id)}
                style={
                  selectedProfile === p.id
                    ? { background: 'var(--surface)', color: 'var(--ink)' }
                    : undefined
                }
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        <div style={{ padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <div style={{ fontSize: '13px', color: 'var(--ink-secondary)' }}>
            Toggle modules for <strong className="kural-mono">{selectedProfile}</strong>. Disabling a module on your active device hides its tab immediately.
          </div>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
              gap: '12px',
            }}
          >
            {(
              [
                { key: 'read', label: 'Read & Multi-Script Transcript' },
                { key: 'live_pace', label: 'Live Smart Pacing ($0)' },
                { key: 'render_pace', label: 'Rendered MP4 & Car M4A' },
                { key: 'car_audio', label: 'Car Listen Mode' },
                { key: 'voice_accent', label: 'Voice Accent Studio (Gated)' },
                { key: 'voice_lipsync', label: 'MuseTalk 1.5 GPU Lip-Sync' },
                { key: 'batch_queue', label: 'Playlist Batch Queue' },
              ] as const
            ).map((item) => (
              <div
                key={item.key}
                style={{
                  padding: '10px 0',
                  borderBottom: '1px solid var(--border)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: '10px',
                }}
              >
                <span style={{ fontSize: '13px', fontWeight: 500 }}>{item.label}</span>
                <Switch.Root
                  className="kural-switch"
                  checked={profileConfig[item.key]}
                  aria-label={`Toggle ${item.label}`}
                  onCheckedChange={(checked) =>
                    onToggleDeviceModule(selectedProfile, item.key, checked)
                  }
                >
                  <Switch.Thumb className="kural-switch-thumb" />
                </Switch.Root>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* 2. Compute Router & Cost Ledger */}
      <section className="kural-panel" aria-labelledby="settings-compute-heading">
        <div className="kural-panel-head">
          <h2 id="settings-compute-heading" className="kural-panel-title">
            Compute Router &amp; Monthly Budget
          </h2>
          <span className="kural-mono" style={{ fontSize: '12.5px', color: 'var(--jade)', fontWeight: 600 }}>
            {formatMicrosUsd(costSummary.month_spent_micros)} / {formatMicrosUsd(costSummary.monthly_budget_micros)} mo
          </span>
        </div>

        <div style={{ padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '14px' }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <label htmlFor="settings-compute-policy" style={{ fontSize: '13px', fontWeight: 600 }}>
                Hybrid Compute Policy
              </label>
              <select
                id="settings-compute-policy"
                className="kural-select"
                value={config.compute_budget.compute_policy}
                onChange={(e) =>
                  onConfigChange({
                    ...config,
                    compute_budget: {
                      ...config.compute_budget,
                      compute_policy: e.target.value as ComputePolicy,
                    },
                  })
                }
              >
                <option value="auto">Auto (Local M4 Pro via Tailscale → Hetzner/Cloud)</option>
                <option value="local_only">Local Only (Queue when Mac asleep)</option>
                <option value="cloud_only">Cloud Only (Supadata + Hetzner audio)</option>
              </select>
            </div>

            <div
              style={{
                paddingLeft: '14px',
                borderLeft: '1px solid var(--border)',
                display: 'flex',
                flexDirection: 'column',
                gap: '6px',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '13px' }}>
                <span style={{ fontWeight: 600 }}>
                  <span className={`status-dot ${daemonStatus.online ? '' : 'is-offline'}`} />
                  M4 Pro Local Daemon
                </span>
                <span className="kural-mono" style={{ fontSize: '12px', color: daemonStatus.online ? 'var(--jade)' : 'var(--warn)' }}>
                  {daemonStatus.online ? 'Online' : 'Offline'}
                </span>
              </div>
              <div className="kural-mono" style={{ fontSize: '11.5px', color: 'var(--ink-muted)' }}>
                {daemonStatus.hostname ?? 'Not paired'}
              </div>
              <div>
                <button
                  type="button"
                  className="kural-btn-outline"
                  style={{ minHeight: '32px', fontSize: '12px' }}
                  onClick={() => {
                    if (onMintPairToken) {
                      void onMintPairToken()
                        .then((cmd) => setPairCmd(cmd))
                        .catch(() =>
                          setPairCmd(
                            'uv run kural-daemon pair --server https://kural.pragnyalabs.com --token kural_pair_10m_sample',
                          ),
                        );
                    } else {
                      setPairCmd(
                        'uv run kural-daemon pair --server https://kural.pragnyalabs.com --token kural_pair_10m_sample',
                      );
                    }
                  }}
                >
                  <RefreshCw size={13} />
                  Mint 10-min pairing token
                </button>
              </div>
              {pairCmd && (
                <code
                  className="kural-mono"
                  style={{
                    fontSize: '11px',
                    padding: '8px',
                    borderRadius: 'var(--radius-sm)',
                    background: 'var(--surface)',
                    border: '1px solid var(--border)',
                    overflowX: 'auto',
                  }}
                >
                  {pairCmd}
                </code>
              )}
            </div>
          </div>

          {/* Monthly Budget Meter */}
          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '12.5px', marginBottom: '6px' }}>
              <span style={{ fontWeight: 500 }}>Monthly spend vs. $15.00 budget target</span>
              <span className="kural-mono">{monthPct}%</span>
            </div>
            <div style={{ height: '8px', borderRadius: 'var(--radius-pill)', background: 'var(--surface-subtle)', overflow: 'hidden' }}>
              <div
                style={{
                  height: '100%',
                  width: `${monthPct}%`,
                  background: monthPct > 85 ? 'var(--warn)' : 'var(--jade)',
                }}
              />
            </div>
          </div>

          {/* Cost Ledger Table */}
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '12.5px', textAlign: 'left' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border)', color: 'var(--ink-muted)' }}>
                  <th style={{ padding: '8px 10px' }}>Category</th>
                  <th style={{ padding: '8px 10px' }}>Provider</th>
                  <th style={{ padding: '8px 10px' }}>Discourse</th>
                  <th style={{ padding: '8px 10px', textAlign: 'right' }}>Actual Cost</th>
                </tr>
              </thead>
              <tbody>
                {costLedger.map((entry) => (
                  <tr key={entry.id} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td className="kural-mono" style={{ padding: '8px 10px' }}>
                      {entry.category}
                      {entry.is_preview ? ' (30s)' : ''}
                    </td>
                    <td className="kural-mono" style={{ padding: '8px 10px', color: 'var(--ink-secondary)' }}>
                      {entry.provider}
                    </td>
                    <td style={{ padding: '8px 10px', color: 'var(--ink-secondary)' }}>
                      {entry.video_title ?? entry.video_id ?? 'System'}
                    </td>
                    <td className="kural-mono" style={{ padding: '8px 10px', textAlign: 'right', fontWeight: 600 }}>
                      {formatMicrosUsd(entry.actual_cost_micros)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* 3. ASR & Strictly ToS-Safe LLM Router */}
      <section className="kural-panel" aria-labelledby="settings-llm-heading">
        <div className="kural-panel-head">
          <h2 id="settings-llm-heading" className="kural-panel-title" style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
            <ShieldCheck size={16} aria-hidden="true" />
            ASR &amp; Strictly ToS-Safe LLM Router
          </h2>
          <span className="kural-mono" style={{ fontSize: '11.5px', color: 'var(--jade)' }}>
            Sanctioned providers only
          </span>
        </div>

        <div style={{ padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
          <div style={{ fontSize: '13px', color: 'var(--ink-secondary)', lineHeight: 1.5 }}>
            Only official BYOK keys (Gemini, OpenAI, Anthropic, OpenRouter), official <em>Sign in with ChatGPT</em> PKCE, unmodified local <code className="kural-mono">claude -p</code>, Ollama, LM Studio, and macOS Apple Foundation Models / MLX are permitted.
          </div>

          {/* Ollama CORS Setup */}
          <div
            style={{
              paddingTop: '14px',
              borderTop: '1px solid var(--border)',
              display: 'flex',
              flexDirection: 'column',
              gap: '8px',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px' }}>
              <span style={{ fontSize: '13px', fontWeight: 600 }}>
                Ollama Local CORS Setup (http://127.0.0.1:11434)
              </span>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button type="button" className="kural-btn-outline" onClick={copyOllamaCommand}>
                  {copiedOllama ? <Check size={14} /> : <Copy size={14} />}
                  {copiedOllama ? 'Copied' : 'Copy OLLAMA_ORIGINS'}
                </button>
                <button
                  type="button"
                  className="kural-btn-outline"
                  disabled={probingTarget === 'ollama'}
                  onClick={() => void runProbe('ollama')}
                >
                  <Wifi size={14} />
                  Test Ollama
                </button>
              </div>
            </div>
            <code
              className="kural-mono"
              style={{
                fontSize: '11.5px',
                padding: '8px 10px',
                borderRadius: 'var(--radius-sm)',
                background: 'var(--surface)',
                border: '1px solid var(--border)',
                overflowX: 'auto',
              }}
            >
              {OLLAMA_CORS_CMD}
            </code>
            {probes.ollama && (
              <div style={{ fontSize: '12.5px', color: probes.ollama.status === 'connected' ? 'var(--jade)' : 'var(--warn)' }}>
                {probes.ollama.detail}
              </div>
            )}
          </div>

          {/* LM Studio & Apple FM Probes */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: '16px', paddingTop: '14px', borderTop: '1px solid var(--border)' }}>
            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                gap: '8px',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' }}>
                <span style={{ fontSize: '13px', fontWeight: 600 }}>LM Studio (127.0.0.1:1234)</span>
                <button
                  type="button"
                  className="kural-btn-outline"
                  disabled={probingTarget === 'lmstudio'}
                  onClick={() => void runProbe('lmstudio')}
                >
                  <Wifi size={14} />
                  Test
                </button>
              </div>
              <div style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
                In LM Studio: Developer tab → Start Server → toggle Enable CORS.
              </div>
              {probes.lmstudio && (
                <div style={{ fontSize: '12px', color: probes.lmstudio.status === 'connected' ? 'var(--jade)' : 'var(--warn)' }}>
                  {probes.lmstudio.detail}
                </div>
              )}
            </div>

            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                gap: '8px',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' }}>
                <span style={{ fontSize: '13px', fontWeight: 600 }}>Apple FM / Local Claude CLI</span>
                <button
                  type="button"
                  className="kural-btn-outline"
                  disabled={probingTarget === 'apple_fm'}
                  onClick={() => void runProbe('apple_fm')}
                >
                  <Wifi size={14} />
                  Probe
                </button>
              </div>
              <div style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
                Runs exclusively on your paired Mac M4 Pro daemon at $0 incremental cost.
              </div>
              {probes.apple_fm && (
                <div style={{ fontSize: '12px', color: probes.apple_fm.status === 'connected' ? 'var(--jade)' : 'var(--warn)' }}>
                  {probes.apple_fm.detail}
                </div>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* 4. Channel Presets Editor */}
      <section className="kural-panel" aria-labelledby="settings-presets-heading">
        <div className="kural-panel-head">
          <h2 id="settings-presets-heading" className="kural-panel-title">
            Channel Presets
          </h2>
          <span className="kural-mono" style={{ fontSize: '12px', color: 'var(--ink-muted)' }}>
            {presets.length} presets
          </span>
        </div>

        <div style={{ padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          {presets.map((preset) => (
            <div
              key={preset.id}
              style={{
                padding: '10px 0',
                borderBottom: '1px solid var(--border)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: '12px',
                flexWrap: 'wrap',
              }}
            >
              <div>
                <div style={{ fontSize: '13.5px', fontWeight: 600 }}>{preset.name}</div>
                <div className="kural-mono" style={{ display: 'flex', gap: '14px', flexWrap: 'wrap', fontSize: '11.5px', color: 'var(--ink-muted)' }}>
                  <span>{preset.match_rules_json.channel_handles.join(', ') || 'Custom rule'}</span>
                  <span>ASR: {preset.asr_provider_chain_json[0]}</span>
                </div>
              </div>
              {!preset.is_builtin && (
                <button
                  type="button"
                  className="kural-icon-btn"
                  aria-label={`Delete preset ${preset.name}`}
                  onClick={() => onDeletePreset(preset.id)}
                >
                  <Trash2 size={14} />
                </button>
              )}
            </div>
          ))}

          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            <input
              type="text"
              className="kural-field"
              style={{ flex: 1, minWidth: '170px' }}
              value={newPresetName}
              onChange={(e) => setNewPresetName(e.target.value)}
              placeholder="New preset name (e.g. AI Systems Talks)"
              aria-label="New channel preset name"
            />
            <input
              type="text"
              className="kural-field"
              style={{ width: '180px' }}
              value={newPresetHandle}
              onChange={(e) => setNewPresetHandle(e.target.value)}
              placeholder="@ChannelHandle"
              aria-label="Channel handle"
            />
            <button
              type="button"
              className="kural-btn-outline"
              onClick={() => {
                if (!newPresetName.trim()) return;
                onAddPreset(newPresetName.trim(), newPresetHandle.trim());
                setNewPresetName('');
                setNewPresetHandle('');
              }}
            >
              <Plus size={14} />
              Add preset
            </button>
          </div>
        </div>
      </section>

      {/* 5. Keyterm Packs Editor */}
      <section className="kural-panel" aria-labelledby="settings-keyterms-heading">
        <div className="kural-panel-head">
          <h2 id="settings-keyterms-heading" className="kural-panel-title">
            Keyterm Glossary Packs (Up to 50 Terms per Sarvam Request)
          </h2>
        </div>

        <div style={{ padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: '16px' }}>
          {keytermPacks.map((pack) => (
            <div
              key={pack.id}
              style={{
                paddingBottom: '14px',
                borderBottom: '1px solid var(--border)',
                display: 'flex',
                flexDirection: 'column',
                gap: '10px',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: '13.5px', fontWeight: 600 }}>{pack.name}</span>
                <span className="kural-mono" style={{ fontSize: '11.5px', color: 'var(--ink-muted)' }}>
                  {pack.terms_json.length}/50 terms
                </span>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                {pack.terms_json.map((entry) => (
                  <span
                    key={entry.term}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '5px',
                      padding: '4px 10px',
                      borderRadius: 'var(--radius-pill)',
                      border: '1px solid var(--border-strong)',
                      background: 'var(--surface)',
                      fontSize: '12px',
                    }}
                  >
                    <span>{entry.term}</span>
                    {entry.script_hint && (
                      <span style={{ color: 'var(--ink-muted)' }}>{entry.script_hint}</span>
                    )}
                    <button
                      type="button"
                      onClick={() => onRemoveKeytermFromPack(pack.id, entry.term)}
                      aria-label={`Remove ${entry.term} from ${pack.name}`}
                      style={{
                        border: 'none',
                        background: 'transparent',
                        padding: 0,
                        display: 'grid',
                        placeItems: 'center',
                        color: 'var(--ink-muted)',
                      }}
                    >
                      <X size={12} />
                    </button>
                  </span>
                ))}
              </div>
              <div style={{ display: 'flex', gap: '8px' }}>
                <input
                  type="text"
                  className="kural-field"
                  value={termDrafts[pack.id] ?? ''}
                  onChange={(e) =>
                    setTermDrafts((prev) => ({ ...prev, [pack.id]: e.target.value }))
                  }
                  placeholder={`Add term to ${pack.name}`}
                  aria-label={`Add term to ${pack.name}`}
                />
                <button
                  type="button"
                  className="kural-btn-outline"
                  onClick={() => {
                    const val = (termDrafts[pack.id] ?? '').trim();
                    if (!val) return;
                    onAddKeytermToPack(pack.id, val);
                    setTermDrafts((prev) => ({ ...prev, [pack.id]: '' }));
                  }}
                >
                  Add
                </button>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* 6. Prompt Templates Editor */}
      <section className="kural-panel" aria-labelledby="settings-prompts-heading">
        <div className="kural-panel-head">
          <h2 id="settings-prompts-heading" className="kural-panel-title">
            Summary Prompt Templates
          </h2>
          <select
            aria-label="Select prompt template to edit"
            className="kural-select"
            style={{ width: 'auto', minHeight: '34px' }}
            value={activeTemplate?.id ?? ''}
            onChange={(e) => setEditingTplId(e.target.value)}
          >
            {templates.map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </select>
        </div>

        {activeTemplate && (
          <div style={{ padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <label htmlFor="tpl-system" style={{ fontSize: '12.5px', fontWeight: 600 }}>
                System prompt
              </label>
              <textarea
                id="tpl-system"
                className="kural-textarea"
                rows={2}
                value={activeTemplate.system_prompt}
                onChange={(e) =>
                  onUpdateTemplate({ ...activeTemplate, system_prompt: e.target.value })
                }
              />
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <label htmlFor="tpl-user" style={{ fontSize: '12.5px', fontWeight: 600 }}>
                User prompt template (variables: {'{{title}}'}, {'{{keyterms}}'}, {'{{transcript}}'})
              </label>
              <textarea
                id="tpl-user"
                className="kural-textarea kural-mono"
                rows={3}
                style={{ fontSize: '12px' }}
                value={activeTemplate.user_prompt_template}
                onChange={(e) =>
                  onUpdateTemplate({
                    ...activeTemplate,
                    user_prompt_template: e.target.value,
                  })
                }
              />
            </div>
          </div>
        )}
      </section>

      {/* 7. Passkeys (Touch ID / Face ID / Security Keys) */}
      <section className="kural-panel" aria-labelledby="settings-passkeys-heading">
        <div className="kural-panel-head">
          <h2 id="settings-passkeys-heading" className="kural-panel-title" style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
            <Fingerprint size={15} aria-hidden="true" />
            Passkeys (Touch ID / Face ID)
          </h2>
          <span className="kural-mono" style={{ fontSize: '11.5px', color: 'var(--ink-muted)' }}>
            {passkeys.length} enrolled
          </span>
        </div>

        <div style={{ padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          {passkeys.length === 0 ? (
            <div style={{ fontSize: '13px', color: 'var(--ink-secondary)' }}>
              No passkeys enrolled yet. Add your MacBook Touch ID or phone Face ID for passwordless sign-in.
            </div>
          ) : (
            passkeys.map((pk) => (
              <div
                key={pk.id}
                style={{
                  padding: '10px 0',
                  borderBottom: '1px solid var(--border)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: '12px',
                  flexWrap: 'wrap',
                }}
              >
                <div>
                  <div style={{ fontSize: '13.5px', fontWeight: 600 }}>{pk.label}</div>
                  <div
                    className="kural-mono"
                    style={{
                      display: 'flex',
                      gap: '14px',
                      flexWrap: 'wrap',
                      fontSize: '11.5px',
                      color: 'var(--ink-muted)',
                    }}
                  >
                    <span>ID {pk.credential_id.slice(0, 12)}</span>
                    <span>
                      {pk.last_used_at ? 'Used recently' : 'Never used'}
                    </span>
                  </div>
                </div>
                <button
                  type="button"
                  className="kural-btn-outline"
                  style={{ minHeight: '44px' }}
                  disabled={passkeyBusy || !onDeletePasskey}
                  onClick={() => onDeletePasskey?.(pk.id)}
                >
                  <Trash2 size={14} aria-hidden="true" />
                  Remove
                </button>
              </div>
            ))
          )}

          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            <input
              type="text"
              className="kural-field"
              style={{ flex: 1, minWidth: '200px' }}
              value={passkeyLabel}
              maxLength={120}
              onChange={(e) => setPasskeyLabel(e.target.value)}
              placeholder="MacBook Touch ID"
              aria-label="New passkey label"
            />
            <button
              type="button"
              className="kural-btn-outline"
              style={{ minHeight: '44px' }}
              disabled={passkeyBusy || !onRegisterPasskey}
              onClick={() => {
                onRegisterPasskey?.(passkeyLabel.trim() || 'MacBook Touch ID');
                setPasskeyLabel('');
              }}
            >
              <Plus size={14} aria-hidden="true" />
              {passkeyBusy ? 'Registering…' : 'Register passkey'}
            </button>
          </div>

          {passkeyNotice && (
            <div style={{ fontSize: '12.5px', color: 'var(--ink-secondary)', lineHeight: 1.45 }}>
              {passkeyNotice}
            </div>
          )}
        </div>
      </section>

      {/* 8. Extension PAT Token Manager & v1 Export Scope */}
      <section className="kural-panel" aria-labelledby="settings-pat-heading">
        <div className="kural-panel-head">
          <h2 id="settings-pat-heading" className="kural-panel-title" style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
            <Key size={15} aria-hidden="true" />
            Chrome / Comet Extension Tokens (PAT)
          </h2>
        </div>

        <div style={{ padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          {pats.map((pat) => (
            <div
              key={pat.id}
              style={{
                padding: '10px 0',
                borderBottom: '1px solid var(--border)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: '12px',
                flexWrap: 'wrap',
              }}
            >
              <div>
                <div style={{ fontSize: '13.5px', fontWeight: 600 }}>{pat.label}</div>
                <div className="kural-mono" style={{ fontSize: '11.5px', color: 'var(--ink-muted)' }}>
                  {pat.token_once ? pat.token_once : `${pat.prefix}••••••••`}
                </div>
              </div>
              <button
                type="button"
                className="kural-btn-outline"
                onClick={() => onRevokePat(pat.id)}
              >
                <Trash2 size={14} />
                Revoke
              </button>
            </div>
          ))}

          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            <input
              type="text"
              className="kural-field"
              style={{ flex: 1, minWidth: '200px' }}
              value={patLabel}
              onChange={(e) => setPatLabel(e.target.value)}
              placeholder="Device label (e.g. Comet Desktop)"
              aria-label="New extension token label"
            />
            <button
              type="button"
              className="kural-btn-primary"
              onClick={() => {
                if (!patLabel.trim()) return;
                onCreatePat(patLabel.trim());
                setPatLabel('');
              }}
            >
              <Plus size={14} />
              Create token
            </button>
          </div>

          <div
            style={{
              marginTop: '6px',
              paddingTop: '12px',
              borderTop: '1px solid var(--border)',
              fontSize: '12.5px',
              color: 'var(--ink-muted)',
            }}
          >
            v1 export targets: Markdown, SRT, VTT, JSON, and Private Podcast RSS. One-click Obsidian vault and Kosha bookmark export are deferred past v1.
          </div>
        </div>
      </section>
    </div>
  );
}
