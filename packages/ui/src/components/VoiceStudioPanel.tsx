import { useEffect, useRef, useState } from 'react';
import { Switch } from '@base-ui/react/switch';
import { Play, Pause, AlertTriangle, CheckCircle2, Loader2 } from 'lucide-react';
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
  supportsSpeaker?: boolean;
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
    supportsSpeaker: true,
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

const TARGET_ACCENTS = [
  { id: 'american', label: 'American English' },
  { id: 'british', label: 'British English' },
  { id: 'australian', label: 'Australian English' },
  { id: 'canadian', label: 'Canadian English' },
  { id: 'indian', label: 'Indian English' },
  { id: 'scottish', label: 'Scottish English' },
  { id: 'nigerian', label: 'Nigerian English' },
  { id: 'south_african', label: 'South African English' },
];

const SARVAM_SPEAKERS = [
  { id: 'priya', label: 'Priya' },
  { id: 'shubh', label: 'Shubh' },
  { id: 'aditya', label: 'Aditya' },
  { id: 'ritu', label: 'Ritu' },
  { id: 'kavitha', label: 'Kavitha' },
  { id: 'gokul', label: 'Gokul' },
  { id: 'anand', label: 'Anand' },
];

const LIPSYNC_GPU_USD = 0.85;

function formatClock(sec: number): string {
  const safe = Math.max(0, Math.floor(Number.isFinite(sec) ? sec : 0));
  const m = Math.floor(safe / 60);
  const s = safe % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

export interface VoiceRenderPayload {
  audioProvider: VoiceAudioProvider;
  lipsyncProvider: VoiceLipsyncProvider | null;
  accent: number;
  melody: number;
  cadence: number;
  targetAccent?: string;
  sarvamSpeaker?: string;
  estimatedTotalUsd: number;
}

export interface VoicePreviewCallbackResult {
  estimatedTotalUsd?: number;
  previewCostUsd?: number;
  previewUrl?: string | null;
  confirmationExpiresAt?: string | null;
  previewLabel?: string;
}

export interface VoiceStudioPanelProps {
  perJobCostCapUsd: number;
  initialLipsync?: boolean;
  originalAudioUrl?: string | null;
  isSample?: boolean;
  onGeneratePreview?: (
    payload: VoiceRenderPayload,
  ) => Promise<VoicePreviewCallbackResult | void> | VoicePreviewCallbackResult | void;
  onConfirmRender?: (payload: VoiceRenderPayload) => Promise<void> | void;
}

export function VoiceStudioPanel({
  perJobCostCapUsd,
  initialLipsync = false,
  originalAudioUrl = null,
  isSample = false,
  onGeneratePreview,
  onConfirmRender,
}: VoiceStudioPanelProps) {
  const [engineId, setEngineId] = useState<VoiceAudioProvider>('elevenlabs_vc_v2');
  const [targetAccent, setTargetAccent] = useState<string>('american');
  const [sarvamSpeaker, setSarvamSpeaker] = useState<string>('priya');
  const [accent, setAccent] = useState(70);
  const [melody, setMelody] = useState(80);
  const [cadence, setCadence] = useState(85);
  const [lipsyncEnabled, setLipsyncEnabled] = useState(initialLipsync);

  const [compareSource, setCompareSource] = useState<'converted' | 'original'>('converted');
  const [loadingPreview, setLoadingPreview] = useState(false);
  const [previewPlaying, setPreviewPlaying] = useState(false);
  const [previewSec, setPreviewSec] = useState(0);
  const [previewDuration, setPreviewDuration] = useState(30);
  const [previewHeard, setPreviewHeard] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewExpiresAtMs, setPreviewExpiresAtMs] = useState<number | null>(null);
  const [previewLabel, setPreviewLabel] = useState<string | null>(null);
  const [liveEstimateUsd, setLiveEstimateUsd] = useState<number | null>(null);
  const [gateError, setGateError] = useState<string | null>(null);
  const [autoplayNotice, setAutoplayNotice] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [spendConfirmed, setSpendConfirmed] = useState(false);
  const [jobMessage, setJobMessage] = useState<string>('No paid job queued.');
  const [jobApproved, setJobApproved] = useState(false);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const pendingAutoPlayRef = useRef(false);
  const requestGenRef = useRef(0);

  const selectedEngine =
    VOICE_ENGINES.find((e) => e.id === engineId) ?? VOICE_ENGINES[0];
  const gpuCost = lipsyncEnabled ? LIPSYNC_GPU_USD : 0;
  const fallbackEstimate = Number((selectedEngine.estCostUsd + gpuCost).toFixed(2));
  const estimatedTotal = liveEstimateUsd ?? fallbackEstimate;
  const displayAudioCost =
    liveEstimateUsd !== null
      ? Math.max(0, Number((liveEstimateUsd - gpuCost).toFixed(2)))
      : selectedEngine.estCostUsd;
  const exceedsCap = estimatedTotal > perJobCostCapUsd;

  const activeAudioSrc =
    compareSource === 'original' && originalAudioUrl ? originalAudioUrl : previewUrl;

  useEffect(() => {
    const el = audioRef.current;
    if (!el || !activeAudioSrc || !pendingAutoPlayRef.current) return;
    pendingAutoPlayRef.current = false;
    const playResult = el.play();
    if (playResult && typeof playResult.then === 'function') {
      void playResult
        .then(() => {
          setAutoplayNotice(null);
        })
        .catch(() => {
          setPreviewPlaying(false);
          setAutoplayNotice('Sample ready — press play on the audio player below to listen.');
        });
    }
  }, [activeAudioSrc]);

  // Reset preview & confirmation whenever audio parameters change
  function resetConfirmation() {
    requestGenRef.current += 1;
    const el = audioRef.current;
    if (el) {
      el.pause();
      el.currentTime = 0;
    }
    pendingAutoPlayRef.current = false;
    setLoadingPreview(false);
    setSpendConfirmed(false);
    setJobApproved(false);
    setLiveEstimateUsd(null);
    setPreviewUrl(null);
    setPreviewExpiresAtMs(null);
    setPreviewLabel(null);
    setPreviewPlaying(false);
    setPreviewSec(0);
    setPreviewDuration(30);
    setPreviewHeard(false);
    setCompareSource('converted');
    setGateError(null);
    setAutoplayNotice(null);
  }

  async function generateNewPreview() {
    setGateError(null);
    setAutoplayNotice(null);
    setLoadingPreview(true);
    const reqGen = ++requestGenRef.current;
    try {
      const payload: VoiceRenderPayload = {
        audioProvider: engineId,
        lipsyncProvider: lipsyncEnabled ? 'musetalk_1_5' : null,
        accent,
        melody,
        cadence,
        targetAccent: selectedEngine.supportsSliders ? targetAccent : undefined,
        sarvamSpeaker: selectedEngine.supportsSpeaker ? sarvamSpeaker : undefined,
        estimatedTotalUsd: fallbackEstimate,
      };
      const res = await onGeneratePreview?.(payload);
      if (reqGen !== requestGenRef.current) return;
      if (res && typeof res.estimatedTotalUsd === 'number') {
        setLiveEstimateUsd(Number(res.estimatedTotalUsd.toFixed(2)));
      }
      if (res && typeof res.previewUrl === 'string' && res.previewUrl.length > 0) {
        pendingAutoPlayRef.current = true;
        setCompareSource('converted');
        setPreviewUrl(res.previewUrl);
        setPreviewLabel(res.previewLabel ?? null);
        const expMs = res.confirmationExpiresAt ? Date.parse(res.confirmationExpiresAt) : NaN;
        setPreviewExpiresAtMs(Number.isFinite(expMs) ? expMs : null);
      } else {
        setGateError(
          'No preview audio was returned for this selection. Check cached source audio or upload a file in Studio.',
        );
      }
    } catch (err) {
      if (reqGen !== requestGenRef.current) return;
      setGateError(
        err instanceof Error ? err.message : 'Preview request failed.',
      );
    } finally {
      if (reqGen === requestGenRef.current) {
        setLoadingPreview(false);
      }
    }
  }

  async function togglePreview() {
    if (loadingPreview) return;
    const el = audioRef.current;

    if (previewPlaying && el) {
      el.pause();
      return;
    }

    const previewExpired =
      previewExpiresAtMs !== null && Date.now() >= previewExpiresAtMs;
    if (activeAudioSrc && el && !previewExpired) {
      setGateError(null);
      setAutoplayNotice(null);
      try {
        await el.play();
      } catch {
        setAutoplayNotice('Browser blocked autoplay — press play directly on the audio control below.');
      }
      return;
    }

    if (previewExpired) {
      resetConfirmation();
    }
    await generateNewPreview();
  }

  async function handleRegeneratePreview() {
    if (loadingPreview) return;
    resetConfirmation();
    await generateNewPreview();
  }

  function switchCompareSource(next: 'converted' | 'original') {
    if (next === compareSource) return;
    const el = audioRef.current;
    if (el) {
      el.pause();
      el.currentTime = 0;
    }
    setPreviewPlaying(false);
    setPreviewSec(0);
    setCompareSource(next);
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
        targetAccent: selectedEngine.supportsSliders ? targetAccent : undefined,
        sarvamSpeaker: selectedEngine.supportsSpeaker ? sarvamSpeaker : undefined,
        estimatedTotalUsd: estimatedTotal,
      });
      setJobApproved(true);
      setJobMessage(
        `Confirmed (${formatUsd(estimatedTotal)} max) — queued ${selectedEngine.name}${lipsyncEnabled ? ' + MuseTalk 1.5' : ''}.`,
      );
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Failed to confirm voice job.';
      if (/expired|403/i.test(message)) {
        setPreviewUrl(null);
        setPreviewExpiresAtMs(null);
        setPreviewLabel(null);
        setSpendConfirmed(false);
      }
      setGateError(message);
    } finally {
      setConfirming(false);
    }
  }

  const canApprove = spendConfirmed && !exceedsCap && !confirming;
  const progressPct =
    previewDuration > 0 ? Math.min(100, (previewSec / previewDuration) * 100) : 0;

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

        {/* ElevenLabs VC v2 Target Accent + Sliders */}
        {selectedEngine.supportsSliders && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
            <div style={{ maxWidth: '280px', display: 'flex', flexDirection: 'column', gap: '6px' }}>
              <label htmlFor="kural-voice-target-accent" style={{ fontSize: '13px', fontWeight: 500 }}>
                Target accent
              </label>
              <select
                id="kural-voice-target-accent"
                className="kural-select"
                value={targetAccent}
                onChange={(e) => {
                  setTargetAccent(e.target.value);
                  resetConfirmation();
                }}
              >
                {TARGET_ACCENTS.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                  </option>
                ))}
              </select>
            </div>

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
                  onChange={(e) => {
                    setAccent(Number(e.target.value));
                    resetConfirmation();
                  }}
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
                  onChange={(e) => {
                    setMelody(Number(e.target.value));
                    resetConfirmation();
                  }}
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
                  onChange={(e) => {
                    setCadence(Number(e.target.value));
                    resetConfirmation();
                  }}
                />
              </div>
            </div>
          </div>
        )}

        {/* Sarvam Dub Speaker Selector */}
        {selectedEngine.supportsSpeaker && (
          <div style={{ maxWidth: '280px', display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <label htmlFor="kural-voice-sarvam-speaker" style={{ fontSize: '13px', fontWeight: 500 }}>
              Target speaker (Sarvam bulbul:v3)
            </label>
            <select
              id="kural-voice-sarvam-speaker"
              className="kural-select"
              value={sarvamSpeaker}
              onChange={(e) => {
                setSarvamSpeaker(e.target.value);
                resetConfirmation();
              }}
            >
              {SARVAM_SPEAKERS.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.label}
                </option>
              ))}
            </select>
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
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '13px', gap: '10px', flexWrap: 'wrap' }}>
            <span style={{ fontWeight: 600 }}>Mandatory 30-second sample preview</span>
            <span className="kural-mono" style={{ color: 'var(--ink-secondary)' }}>
              {formatClock(previewSec)} / {formatClock(previewDuration)}
            </span>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="kural-btn-outline"
              disabled={loadingPreview}
              onClick={() => void togglePreview()}
            >
              {loadingPreview ? (
                <Loader2 size={14} className="animate-spin" />
              ) : previewPlaying ? (
                <Pause size={14} />
              ) : (
                <Play size={14} />
              )}
              {loadingPreview
                ? 'Generating sample…'
                : previewPlaying
                  ? 'Pause preview'
                  : previewUrl
                    ? 'Play 30s sample'
                    : 'Play 30s sample'}
            </button>

            {previewUrl && !isSample && (
              <button
                type="button"
                className="kural-btn-outline"
                disabled={loadingPreview}
                onClick={() => void handleRegeneratePreview()}
              >
                Regenerate
              </button>
            )}

            {previewUrl && originalAudioUrl && (
              <div
                role="group"
                aria-label="Compare preview audio"
                style={{ display: 'inline-flex', gap: '6px' }}
              >
                <button
                  type="button"
                  className="kural-btn-outline"
                  aria-pressed={compareSource === 'converted'}
                  onClick={() => switchCompareSource('converted')}
                  style={{
                    minHeight: '32px',
                    padding: '4px 10px',
                    fontSize: '12px',
                    background: compareSource === 'converted' ? 'var(--accent-soft)' : undefined,
                    borderColor: compareSource === 'converted' ? 'var(--accent)' : undefined,
                  }}
                >
                  {previewLabel
                    ? `Converted: ${previewLabel}`
                    : `Converted (${selectedEngine.supportsSliders ? targetAccent : selectedEngine.supportsSpeaker ? sarvamSpeaker : 'preview'})`}
                </button>
                <button
                  type="button"
                  className="kural-btn-outline"
                  aria-pressed={compareSource === 'original'}
                  onClick={() => switchCompareSource('original')}
                  style={{
                    minHeight: '32px',
                    padding: '4px 10px',
                    fontSize: '12px',
                    background: compareSource === 'original' ? 'var(--accent-soft)' : undefined,
                    borderColor: compareSource === 'original' ? 'var(--accent)' : undefined,
                  }}
                >
                  Original
                </button>
              </div>
            )}

            <div
              style={{
                flex: 1,
                minWidth: '120px',
                height: '8px',
                borderRadius: 'var(--radius-pill)',
                background: 'var(--surface-subtle)',
                overflow: 'hidden',
              }}
            >
              <div
                style={{
                  height: '100%',
                  width: `${progressPct}%`,
                  background: 'var(--accent)',
                  transition: 'width 120ms linear',
                }}
              />
            </div>
          </div>

          {activeAudioSrc && (
            <audio
              ref={audioRef}
              controls
              preload="metadata"
              src={activeAudioSrc}
              aria-label="30-second voice preview audio"
              onLoadedMetadata={(e) => {
                const dur = e.currentTarget.duration;
                if (Number.isFinite(dur) && dur > 0) setPreviewDuration(dur);
              }}
              onTimeUpdate={(e) => {
                setPreviewSec(e.currentTarget.currentTime);
              }}
              onPlay={() => {
                setPreviewPlaying(true);
                setPreviewHeard(true);
                setAutoplayNotice(null);
              }}
              onPause={() => setPreviewPlaying(false)}
              onEnded={() => setPreviewPlaying(false)}
              onError={() => {
                setPreviewPlaying(false);
                setGateError('Failed to decode preview audio stream.');
              }}
              style={{ width: '100%' }}
            />
          )}

          {autoplayNotice && (
            <div style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
              {autoplayNotice}
            </div>
          )}

          {previewHeard && activeAudioSrc && (
            <div style={{ fontSize: '12px', color: 'var(--jade)' }}>
              Playing real{' '}
              {compareSource === 'original'
                ? 'original source'
                : previewLabel || selectedEngine.name}{' '}
              audio
              {isSample && compareSource === 'converted'
                ? '.'
                : '. Check accent naturalness before approving full spend.'}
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
