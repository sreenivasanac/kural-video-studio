import { useState, type KeyboardEvent } from 'react';
import { Dialog } from '@base-ui/react/dialog';
import { Switch } from '@base-ui/react/switch';
import { X } from 'lucide-react';
import {
  estimatePacedDuration,
  formatDuration,
  type ComputePolicy,
  type EffectiveVideoConfig,
  type PromptTemplate,
} from '@kural/shared-types';

export interface ConfigDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  config: EffectiveVideoConfig;
  onChange: (next: EffectiveVideoConfig) => void;
  templates: PromptTemplate[];
  origDurationSec: number;
  onApply?: () => void;
}

const ASR_OPTIONS = [
  { value: 'auto', label: 'Auto (Indic → Sarvam, EN → Captions/Local)' },
  { value: 'sarvam:saaras:v4', label: 'Sarvam saaras:v4 (Codemix)' },
  { value: 'gemini-3.5-flash', label: 'Gemini 3.5 Flash (Multimodal)' },
  { value: 'indicconformer', label: 'IndicConformer (Local M4 Pro · $0)' },
  { value: 'shruti', label: 'Shruti Offline Draft ($0)' },
  { value: 'kapture-v3', label: 'Kapture V3 (Budget Indic Cloud)' },
];

export function ConfigDrawer({
  open,
  onOpenChange,
  config,
  onChange,
  templates,
  origDurationSec,
  onApply,
}: ConfigDrawerProps) {
  const [newTerm, setNewTerm] = useState('');

  const paceEst = estimatePacedDuration(origDurationSec, config.pacing);
  const currentAsr = config.asr_provider_chain[0] ?? 'sarvam:saaras:v4';

  function addKeyterm() {
    const trimmed = newTerm.trim();
    if (!trimmed) return;
    if (
      config.extra_keyterms.includes(trimmed) ||
      config.extra_keyterms.length >= 50
    ) {
      setNewTerm('');
      return;
    }
    onChange({
      ...config,
      extra_keyterms: [...config.extra_keyterms, trimmed],
    });
    setNewTerm('');
  }

  function handleKeytermKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Enter') {
      e.preventDefault();
      addKeyterm();
    }
  }

  function removeKeyterm(term: string) {
    onChange({
      ...config,
      extra_keyterms: config.extra_keyterms.filter((t) => t !== term),
    });
  }

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Backdrop className="kural-drawer-backdrop" />
        <Dialog.Popup className="kural-drawer-popup">
          <div
            style={{
              padding: '16px 20px',
              borderBottom: '1px solid var(--border)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: '12px',
            }}
          >
            <Dialog.Title className="kural-panel-title">
              Layer 2 Pipeline Configuration
            </Dialog.Title>
            <Dialog.Close className="kural-icon-btn" aria-label="Close configuration">
              <X size={16} />
            </Dialog.Close>
          </div>

          <div
            style={{
              flex: 1,
              overflowY: 'auto',
              padding: '18px 20px',
              display: 'flex',
              flexDirection: 'column',
              gap: '18px',
            }}
          >
            {/* ASR Router */}
            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                gap: '8px',
                paddingBottom: '16px',
                borderBottom: '1px solid var(--border)',
              }}
            >
              <label
                htmlFor="kural-drawer-asr"
                style={{ fontSize: '13px', fontWeight: 600 }}
              >
                ASR Provider Router
              </label>
              <select
                id="kural-drawer-asr"
                className="kural-select"
                value={currentAsr}
                onChange={(e) => {
                  const chosen = e.target.value;
                  const rest = config.asr_provider_chain.filter((p) => p !== chosen);
                  onChange({
                    ...config,
                    asr_provider_chain: [chosen, ...rest],
                  });
                }}
              >
                {ASR_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            {/* Editable Keyterm Chip Pack */}
            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                gap: '10px',
                paddingBottom: '16px',
                borderBottom: '1px solid var(--border)',
              }}
            >
              <div
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  fontSize: '13px',
                  fontWeight: 600,
                }}
              >
                <span>Channel Keyterm Pack</span>
                <span className="kural-mono" style={{ fontSize: '11.5px', color: 'var(--ink-muted)' }}>
                  {config.extra_keyterms.length}/50
                </span>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                {config.extra_keyterms.map((term) => (
                  <span
                    key={term}
                    style={{
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: '6px',
                      padding: '4px 10px',
                      borderRadius: 'var(--radius-pill)',
                      border: '1px solid var(--border-strong)',
                      background: 'var(--ground)',
                      fontSize: '12.5px',
                    }}
                  >
                    <span>{term}</span>
                    <button
                      type="button"
                      onClick={() => removeKeyterm(term)}
                      aria-label={`Remove ${term}`}
                      style={{
                        border: 'none',
                        background: 'transparent',
                        width: '18px',
                        height: '18px',
                        display: 'grid',
                        placeItems: 'center',
                        color: 'var(--ink-muted)',
                        padding: 0,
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
                  value={newTerm}
                  onChange={(e) => setNewTerm(e.target.value)}
                  onKeyDown={handleKeytermKeyDown}
                  placeholder="Add term (e.g. Narayana, Maya)"
                  aria-label="Add keyterm"
                />
                <button
                  type="button"
                  className="kural-btn-outline"
                  onClick={addKeyterm}
                >
                  Add
                </button>
              </div>
            </div>

            {/* Pacing Sliders */}
            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                gap: '14px',
                paddingBottom: '16px',
                borderBottom: '1px solid var(--border)',
              }}
            >
              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    fontSize: '13px',
                    fontWeight: 500,
                  }}
                >
                  <label htmlFor="kural-drawer-pause">Pause floor (0.15s–0.50s)</label>
                  <span className="kural-mono">
                    {(config.pacing.pause_floor_ms / 1000).toFixed(2)}s
                  </span>
                </div>
                <input
                  id="kural-drawer-pause"
                  className="kural-range"
                  type="range"
                  min={150}
                  max={500}
                  step={50}
                  value={config.pacing.pause_floor_ms}
                  onChange={(e) =>
                    onChange({
                      ...config,
                      pacing: {
                        ...config.pacing,
                        pause_floor_ms: Number(e.target.value),
                      },
                    })
                  }
                />
                <div
                  className="kural-mono"
                  style={{ fontSize: '12px', color: 'var(--jade)', fontWeight: 500 }}
                >
                  {formatDuration(paceEst.original_sec)} →{' '}
                  {formatDuration(paceEst.paced_sec)} (-{paceEst.saved_pct}%)
                </div>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    fontSize: '13px',
                    fontWeight: 500,
                  }}
                >
                  <label htmlFor="kural-drawer-breath">Breath padding</label>
                  <span className="kural-mono">{config.pacing.breath_pad_ms}ms</span>
                </div>
                <input
                  id="kural-drawer-breath"
                  className="kural-range"
                  type="range"
                  min={40}
                  max={160}
                  step={20}
                  value={config.pacing.breath_pad_ms}
                  onChange={(e) =>
                    onChange({
                      ...config,
                      pacing: {
                        ...config.pacing,
                        breath_pad_ms: Number(e.target.value),
                      },
                    })
                  }
                />
              </div>

              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: '12px',
                }}
              >
                <span style={{ fontSize: '13px', fontWeight: 500 }}>
                  Filler trim (um / uh / ஆ — word timestamps only)
                </span>
                <Switch.Root
                  className="kural-switch"
                  checked={config.pacing.filler_trim_enabled}
                  aria-label="Toggle filler trim"
                  onCheckedChange={(checked) =>
                    onChange({
                      ...config,
                      pacing: {
                        ...config.pacing,
                        filler_trim_enabled: checked,
                      },
                    })
                  }
                >
                  <Switch.Thumb className="kural-switch-thumb" />
                </Switch.Root>
              </div>
            </div>

            {/* Summary Template */}
            <div
              style={{
                display: 'flex',
                flexDirection: 'column',
                gap: '8px',
                paddingBottom: '16px',
                borderBottom: '1px solid var(--border)',
              }}
            >
              <label
                htmlFor="kural-drawer-template"
                style={{ fontSize: '13px', fontWeight: 600 }}
              >
                Summary Prompt Template
              </label>
              <select
                id="kural-drawer-template"
                className="kural-select"
                value={config.prompt_template_id}
                onChange={(e) =>
                  onChange({ ...config, prompt_template_id: e.target.value })
                }
              >
                {templates.map((tpl) => (
                  <option key={tpl.id} value={tpl.id}>
                    {tpl.name}
                  </option>
                ))}
              </select>
            </div>

            {/* Per-Job Cost Cap & Compute Target */}
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(2, minmax(0, 1fr))',
                gap: '12px',
              }}
            >
              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                <label
                  htmlFor="kural-drawer-cap"
                  style={{ fontSize: '13px', fontWeight: 600 }}
                >
                  Per-Job Cost Cap
                </label>
                <select
                  id="kural-drawer-cap"
                  className="kural-select kural-mono"
                  value={config.compute_budget.max_auto_spend_usd.toFixed(2)}
                  onChange={(e) =>
                    onChange({
                      ...config,
                      compute_budget: {
                        ...config.compute_budget,
                        max_auto_spend_usd: parseFloat(e.target.value),
                      },
                    })
                  }
                >
                  <option value="0.50">$0.50</option>
                  <option value="1.00">$1.00</option>
                  <option value="2.00">$2.00</option>
                  <option value="5.00">$5.00</option>
                </select>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                <label
                  htmlFor="kural-drawer-compute"
                  style={{ fontSize: '13px', fontWeight: 600 }}
                >
                  Compute Router
                </label>
                <select
                  id="kural-drawer-compute"
                  className="kural-select"
                  value={config.compute_budget.compute_policy}
                  onChange={(e) =>
                    onChange({
                      ...config,
                      compute_budget: {
                        ...config.compute_budget,
                        compute_policy: e.target.value as ComputePolicy,
                      },
                    })
                  }
                >
                  <option value="auto">Auto: M4 Pro / Cloud</option>
                  <option value="local_only">Local M4 Pro Only ($0)</option>
                  <option value="cloud_only">Hetzner / Cloud API</option>
                </select>
              </div>
            </div>
          </div>

          <div
            style={{
              padding: '14px 20px',
              borderTop: '1px solid var(--border)',
              background: 'var(--ground)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: '12px',
            }}
          >
            <span style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
              Overrides apply to this discourse
            </span>
            <button
              type="button"
              className="kural-btn-primary"
              onClick={() => {
                onApply?.();
                onOpenChange(false);
              }}
            >
              Apply changes
            </button>
          </div>
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
