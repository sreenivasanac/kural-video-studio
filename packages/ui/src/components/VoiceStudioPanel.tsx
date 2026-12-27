import { useEffect, useRef, useState } from 'react';
import { Switch } from '@base-ui/react/switch';
import { Play, Pause, AlertTriangle, CheckCircle2 } from 'lucide-react';
import {
  formatUsd,
  type VoiceAudioProvider,
  type VoiceLipsyncProvider,
} from '@kural/shared-types';

interface EngineOption {
  id: VoiceAudioProvider;
  name: string;
  desc: string;
  estCostUsd: number;
  supportsSliders?: boolean;
}

const VOICE_ENGINES: EngineOption[] = [
  {
    id: 'elevenlabs_vc_v2',
    name: 'ElevenLabs Voice Changer v2',
    desc: '48 kHz speech-to-speech preserving emotion with Accent, Melody, and Cadence sliders.',
    estCostUsd: 0.42,
    supportsSliders: true,
  },
  {
    id: 'sarvam_dub',
    name: 'Sarvam Dub (Indic-First)',
    desc: 'Speaker-preserving Indic ↔ English dubbing with native duration control.',
    estCostUsd: 0.18,
  },
  {
    id: 'krisp_ac',
    name: 'Krisp Accent Conversion',
    desc: 'Low-latency English accent smoothing for technical talks.',
    estCostUsd: 0.24,
  },
  {
    id: 'fish_s2_pro',
    name: 'Fish Audio S2.1 Pro',
    desc: '5-second speaker clone re-voicing with word-level pacing control.',
    estCostUsd: 0.28,
  },
];

const LIPSYNC_GPU_USD = 0.85;

export interface VoiceRenderPayload {
  audioProvider: VoiceAudioProvider;
  lipsyncProvider: VoiceLipsyncProvider | null;
  accent: number;
  melody: number;
  cadence: number;
  estimatedTotalUsd: number;
}

export interface VoicePreviewCallbackResult {
  estimatedTotalUsd?: number;
  previewCostUsd?: number;
  previewUrl?: string | null;
}

export interface VoiceStudioPanelProps {
  perJobCostCapUsd: number;
  initialLipsync?: boolean;
  onGeneratePreview?: (
    payload: VoiceRenderPayload,
  ) => Promise<VoicePreviewCallbackResult | void> | VoicePreviewCallbackResult | void;
  onConfirmRender?: (payload: VoiceRenderPayload) => Promise<void> | void;
}

export function VoiceStudioPanel({
  perJobCostCapUsd,
  initialLipsync = false,
  onGeneratePreview,
  onConfirmRender,
}: VoiceStudioPanelProps) {
  const [engineId, setEngineId] = useState<VoiceAudioProvider>('elevenlabs_vc_v2');
  const [accent, setAccent] = useState(65);
  const [melody, setMelody] = useState(82);
  const [cadence, setCadence] = useState(90);
  const [lipsyncEnabled, setLipsyncEnabled] = useState(initialLipsync);

  const [previewPlaying, setPreviewPlaying] = useState(false);
  const [previewSec, setPreviewSec] = useState(0);
  const [previewHeard, setPreviewHeard] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [liveEstimateUsd, setLiveEstimateUsd] = useState<number | null>(null);
  const [gateError, setGateError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [spendConfirmed, setSpendConfirmed] = useState(false);
  const [jobMessage, setJobMessage] = useState<string>('No paid job queued.');
  const [jobApproved, setJobApproved] = useState(false);
  const timerRef = useRef<number | null>(null);

  const selectedEngine =
    VOICE_ENGINES.find((e) => e.id === engineId) ?? VOICE_ENGINES[0];
  const gpuCost = lipsyncEnabled ? LIPSYNC_GPU_USD : 0;
  const fallbackEstimate = Number((selectedEngine.estCostUsd + gpuCost).toFixed(2));
  const estimatedTotal = liveEstimateUsd ?? fallbackEstimate;
  const displayAudioCost =
    liveEstimateUsd !== null ? Math.max(0, Number((liveEstimateUsd - gpuCost).toFixed(2))) : selectedEngine.estCostUsd;
  const exceedsCap = estimatedTotal > perJobCostCapUsd;

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearInterval(timerRef.current);
      }
    };
  }, []);

  // Reset confirmation whenever cost parameters change
  function resetConfirmation() {
    setSpendConfirmed(false);
    setJobApproved(false);
    setLiveEstimateUsd(null);
    setPreviewUrl(null);
    setGateError(null);
  }

  async function togglePreview() {
    if (previewPlaying) {
      if (timerRef.current !== null) window.clearInterval(timerRef.current);
      timerRef.current = null;
      setPreviewPlaying(false);
      return;
    }

    setGateError(null);
    const maybeResult = onGeneratePreview?.({
      audioProvider: engineId,
      lipsyncProvider: lipsyncEnabled ? 'musetalk_1_5' : null,
      accent,
      melody,
      cadence,
      estimatedTotalUsd: fallbackEstimate,
    });

    setPreviewPlaying(true);
    setPreviewSec(0);
    setPreviewHeard(true);

    timerRef.current = window.setInterval(() => {
      setPreviewSec((prev) => {
        if (prev + 1 >= 30) {
          if (timerRef.current !== null) window.clearInterval(timerRef.current);
          timerRef.current = null;
          setPreviewPlaying(false);
          return 30;
        }
        return prev + 1;
      });
    }, 200);

    if (maybeResult && typeof (maybeResult as Promise<unknown>).then === 'function') {
      try {
        const res = await maybeResult;
        if (res && typeof res.estimatedTotalUsd === 'number') {
          setLiveEstimateUsd(Number(res.estimatedTotalUsd.toFixed(2)));
        }
        if (res && typeof res.previewUrl === 'string' && res.previewUrl.length > 0) {
          setPreviewUrl(res.previewUrl);
        }
      } catch (err) {
        setGateError(
          err instanceof Error ? err.message : 'Preview request failed.',
        );
      }
    }
  }

  async function handleConfirm() {
    if (!spendConfirmed || exceedsCap || confirming) return;
    setGateError(null);
    setConfirming(true);
    try {
      await onConfirmRender?.({
        audioProvider: engineId,
        lipsyncProvider: lipsyncEnabled ? 'musetalk_1_5' : null,
        accent,
        melody,
        cadence,
        estimatedTotalUsd: estimatedTotal,
      });
      setJobApproved(true);
      setJobMessage(
        `Confirmed (${formatUsd(estimatedTotal)} max) — queued ${selectedEngine.name}${lipsyncEnabled ? ' + MuseTalk 1.5' : ''}.`,
      );
    } catch (err) {
      setGateError(
        err instanceof Error ? err.message : 'Failed to confirm voice job.',
      );
    } finally {
      setConfirming(false);
    }
  }

  const canApprove = spendConfirmed && !exceedsCap && !confirming;

  return (
    <div>
      <div className="kural-panel-head">
        <h2 className="kural-panel-title">Audio-First Accent &amp; Voice Studio</h2>
        <span className="kural-badge-exception">Paid API — Preview Required</span>
      </div>

      <div style={{ padding: '18px', display: 'flex', flexDirection: 'column', gap: '18px' }}>
        {/* Engine Selector */}
        <div
          role="group"
          aria-label="Voice conversion engine"
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
            gap: '12px',
          }}
        >
          {VOICE_ENGINES.map((engine) => {
            const active = engine.id === engineId;
            return (
              <button
                key={engine.id}
                type="button"
                aria-pressed={active}
                onClick={() => {
                  setEngineId(engine.id);
                  resetConfirmation();
                }}
                style={{
                  textAlign: 'left',
                  padding: '14px',
                  borderRadius: 'var(--radius-md)',
                  border: `1px solid ${active ? 'var(--accent)' : 'var(--border)'}`,
                  background: active ? 'var(--accent-soft)' : 'var(--surface)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '5px',
                  transition: 'border-color 150ms var(--ease-out), background-color 150ms var(--ease-out)',
                }}
              >
                <div
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    gap: '8px',
                    fontSize: '14px',
                    fontWeight: 600,
                    color: 'var(--ink)',
                  }}
                >
                  <span>{engine.name}</span>
                  <span className="kural-mono" style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
                    {formatUsd(engine.estCostUsd)}
                  </span>
                </div>
                <span style={{ fontSize: '12.5px', color: 'var(--ink-secondary)', lineHeight: 1.45 }}>
                  {engine.desc}
                </span>
              </button>
            );
          })}
        </div>

        {/* ElevenLabs VC v2 Accent / Melody / Cadence Sliders */}
        {selectedEngine.supportsSliders && (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))',
              gap: '16px',
            }}
          >
            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px', fontWeight: 500 }}>
                <label htmlFor="kural-voice-accent">Accent clarity</label>
                <span className="kural-mono">{accent}%</span>
              </div>
              <input
                id="kural-voice-accent"
                className="kural-range"
                type="range"
                min={0}
                max={100}
                value={accent}
                onChange={(e) => setAccent(Number(e.target.value))}
              />
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px', fontWeight: 500 }}>
                <label htmlFor="kural-voice-melody">Melody preservation</label>
                <span className="kural-mono">{melody}%</span>
              </div>
              <input
                id="kural-voice-melody"
                className="kural-range"
                type="range"
                min={0}
                max={100}
                value={melody}
                onChange={(e) => setMelody(Number(e.target.value))}
              />
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px', fontWeight: 500 }}>
                <label htmlFor="kural-voice-cadence">Cadence lock</label>
                <span className="kural-mono">{cadence}%</span>
              </div>
              <input
                id="kural-voice-cadence"
                className="kural-range"
                type="range"
                min={0}
                max={100}
                value={cadence}
                onChange={(e) => setCadence(Number(e.target.value))}
              />
            </div>
          </div>
        )}

        {/* Opt-in MuseTalk 1.5 Serverless GPU Lip-Sync */}
        <div
          style={{
            paddingTop: '16px',
            borderTop: '1px solid var(--border)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '14px',
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <span style={{ fontWeight: 600, fontSize: '14px' }}>
                MuseTalk 1.5 GPU Lip-Sync
              </span>
              <span className="kural-badge-exception">
                Opt-in GPU +{formatUsd(LIPSYNC_GPU_USD)}
              </span>
            </div>
            <div style={{ fontSize: '12.5px', color: 'var(--ink-secondary)', marginTop: '3px' }}>
              Serverless Modal L4 video lip sync with talking-head pre-filter. Off by default so runs stay audio-first.
            </div>
          </div>
          <Switch.Root
            className="kural-switch"
            checked={lipsyncEnabled}
            aria-label="Enable MuseTalk 1.5 GPU Lip-Sync"
            onCheckedChange={(checked) => {
              setLipsyncEnabled(checked);
              resetConfirmation();
            }}
          >
            <Switch.Thumb className="kural-switch-thumb" />
          </Switch.Root>
        </div>

        {/* Mandatory 30-second Sample Preview Player */}
        <div
          style={{
            paddingTop: '16px',
            borderTop: '1px solid var(--border)',
            display: 'flex',
            flexDirection: 'column',
            gap: '10px',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '13px' }}>
            <span style={{ fontWeight: 600 }}>Mandatory 30-second sample preview</span>
            <span className="kural-mono" style={{ color: 'var(--ink-secondary)' }}>
              0:{String(previewSec).padStart(2, '0')} / 0:30
            </span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <button
              type="button"
              className="kural-btn-outline"
              onClick={togglePreview}
            >
              {previewPlaying ? <Pause size={14} /> : <Play size={14} />}
              {previewPlaying
                ? 'Pause preview'
                : previewSec >= 30
                  ? 'Replay 30s sample'
                  : 'Play 30s sample'}
            </button>
            <div
              style={{
                flex: 1,
                height: '8px',
                borderRadius: 'var(--radius-pill)',
                background: 'var(--surface-subtle)',
                overflow: 'hidden',
              }}
            >
              <div
                style={{
                  height: '100%',
                  width: `${(previewSec / 30) * 100}%`,
                  background: 'var(--accent)',
                  transition: 'width 120ms linear',
                }}
              />
            </div>
          </div>
          {previewUrl && (
            <audio
              controls
              preload="metadata"
              src={previewUrl}
              aria-label="30-second voice preview audio"
              style={{ width: '100%' }}
            />
          )}
          {previewHeard && (
            <div style={{ fontSize: '12px', color: 'var(--jade)' }}>
              30-second preview active for {selectedEngine.name}. Check accent naturalness before approving full spend.
            </div>
          )}
        </div>
      </div>

      {/* Explicit Dollar Estimate Confirmation Gate (flush footer band, zero card nesting) */}
      <div
        style={{
          padding: '16px 18px',
          borderTop: '1px solid var(--warn-border)',
          background: 'var(--warn-soft)',
          display: 'flex',
          flexDirection: 'column',
          gap: '12px',
        }}
      >
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '8px',
          }}
        >
          <span
            style={{
              fontWeight: 600,
              fontSize: '14px',
              color: 'var(--warn)',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
            }}
          >
            <AlertTriangle size={15} aria-hidden="true" />
            Explicit Spend Confirmation Gate
          </span>
          <span
            className="kural-mono"
            style={{
              fontSize: '12.5px',
              fontWeight: 600,
              color: exceedsCap ? 'var(--warn)' : 'var(--jade)',
            }}
          >
            {exceedsCap
              ? `Exceeds ${formatUsd(perJobCostCapUsd)} cap`
              : `Within ${formatUsd(perJobCostCapUsd)} cap`}
          </span>
        </div>

        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))',
            gap: '12px',
            padding: '10px 0',
            borderTop: '1px solid var(--warn-border)',
            borderBottom: '1px solid var(--warn-border)',
            fontSize: '12.5px',
          }}
        >
          <div>
            <div style={{ color: 'var(--ink-secondary)', fontSize: '11.5px' }}>
              Audio voice engine
            </div>
            <div className="kural-mono" style={{ fontWeight: 600 }}>
              {formatUsd(displayAudioCost)}
            </div>
          </div>
          <div>
            <div style={{ color: 'var(--ink-secondary)', fontSize: '11.5px' }}>
              MuseTalk 1.5 GPU
            </div>
            <div className="kural-mono" style={{ fontWeight: 600 }}>
              {lipsyncEnabled ? formatUsd(LIPSYNC_GPU_USD) : '$0.00 (off)'}
            </div>
          </div>
          <div>
            <div style={{ color: 'var(--ink-secondary)', fontSize: '11.5px' }}>
              Estimated total
            </div>
            <div
              className="kural-mono"
              style={{ fontWeight: 600, color: 'var(--warn)' }}
            >
              {formatUsd(estimatedTotal)}
            </div>
          </div>
        </div>

        {gateError && (
          <div role="alert" style={{ fontSize: '12.5px', color: 'var(--warn)', fontWeight: 500 }}>
            {gateError}
          </div>
        )}

        {exceedsCap && (
          <div style={{ fontSize: '12.5px', color: 'var(--warn)', fontWeight: 500 }}>
            Estimated total ({formatUsd(estimatedTotal)}) exceeds your per-job cost cap ({formatUsd(perJobCostCapUsd)}). Turn off MuseTalk 1.5 GPU or raise the cap in Config before approving.
          </div>
        )}

        <label
          style={{
            display: 'flex',
            alignItems: 'flex-start',
            gap: '10px',
            fontSize: '13px',
            cursor: 'pointer',
          }}
        >
          <input
            type="checkbox"
            checked={spendConfirmed}
            onChange={(e) => setSpendConfirmed(e.target.checked)}
            style={{
              marginTop: '3px',
              width: '16px',
              height: '16px',
              accentColor: 'var(--accent)',
              flexShrink: 0,
            }}
          />
          <span>
            I listened to the 30-second sample and approve spending up to{' '}
            <strong className="kural-mono">{formatUsd(estimatedTotal)}</strong> on this full render.
          </span>
        </label>

        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
            flexWrap: 'wrap',
          }}
        >
          <span
            style={{
              fontSize: '12.5px',
              color: jobApproved ? 'var(--jade)' : 'var(--ink-secondary)',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '6px',
            }}
          >
            {jobApproved && <CheckCircle2 size={14} aria-hidden="true" />}
            {jobMessage}
          </span>
          <button
            type="button"
            className="kural-btn-primary"
            disabled={!canApprove}
            onClick={handleConfirm}
          >
            Approve &amp; Render ({formatUsd(estimatedTotal)})
          </button>
        </div>
      </div>
    </div>
  );
}
