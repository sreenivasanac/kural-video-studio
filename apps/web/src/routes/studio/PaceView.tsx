import { useRef, useState } from 'react';
import { Switch } from '@base-ui/react/switch';
import {
  Car,
  Check,
  Copy,
  Download,
  Film,
  Headphones,
  Pause,
  Play,
  RefreshCw,
  Rss,
  Upload,
} from 'lucide-react';
import {
  estimatePacedDuration,
  formatDuration,
  formatTimestamp,
  type PacingConfig,
  type RenderJob,
  type StretchEngine,
} from '@kural/shared-types';
import { VadCadenceRibbon } from '@kural/ui';

export type PaceAudioMode = 'paced' | 'live_pace' | 'original';

export interface PaceViewProps {
  origDurationSec: number;
  pacing: PacingConfig;
  onPacingChange: (next: PacingConfig) => void;
  activeSegmentIdx: number;
  renderJobs: RenderJob[];
  rssFeedUrl: string;
  onRenderCarM4a: () => void;
  onRenderPacedMp4: () => void;
  onRotateRss: () => void;
  onOpenCarListen: () => void;
  onPlayArtifact?: (job: RenderJob) => void;
  mediaUrlForJob?: (job: RenderJob) => string;
  activeMediaJobId?: string | null;
  daemonOnline: boolean;
  audioMode: PaceAudioMode;
  onAudioModeChange: (next: PaceAudioMode) => void;
  hasPacedAudio: boolean;
  hasOriginalAudio: boolean;
  playing: boolean;
  onTogglePlay: () => void;
  currentSec: number;
  durationSec: number;
  onSeekSec: (sec: number) => void;
  liveRate: number | null;
  liveCadenceMode: string | null;
  onUploadAudio?: (file: File) => void;
  uploadingAudio?: boolean;
}

export function PaceView({
  origDurationSec,
  pacing,
  onPacingChange,
  activeSegmentIdx,
  renderJobs,
  rssFeedUrl,
  onRenderCarM4a,
  onRenderPacedMp4,
  onRotateRss,
  onOpenCarListen,
  onPlayArtifact,
  mediaUrlForJob,
  activeMediaJobId,
  daemonOnline,
  audioMode,
  onAudioModeChange,
  hasPacedAudio,
  hasOriginalAudio,
  playing,
  onTogglePlay,
  currentSec,
  durationSec,
  onSeekSec,
  liveRate,
  liveCadenceMode,
  onUploadAudio,
  uploadingAudio = false,
}: PaceViewProps) {
  const [copiedRss, setCopiedRss] = useState(false);
  const uploadInputRef = useRef<HTMLInputElement | null>(null);
  const estimate = estimatePacedDuration(origDurationSec, pacing);
  const savedLabel =
    estimate.saved_sec < 60
      ? `${Math.max(0, Math.round(estimate.saved_sec))}s`
      : `${Math.round(estimate.saved_sec / 60)}m`;
  const hasAnyAudio = hasPacedAudio || hasOriginalAudio;
  const effectiveDuration = durationSec > 0 ? durationSec : 0;

  const activeBadge =
    audioMode === 'paced'
      ? 'Rendered Car M4A · -16 LUFS'
      : audioMode === 'live_pace'
        ? liveRate !== null
          ? `${liveRate.toFixed(2)}x ${
              liveCadenceMode === 'SILENCE_RAMP'
                ? 'pause skip'
                : liveCadenceMode === 'BREATH_HOLD'
                  ? 'breath hold'
                  : 'speech'
            }`
          : `${pacing.base_speed.toFixed(2)}x live sliders`
        : '1.00x original source';

  async function copyRssUrl() {
    try {
      await navigator.clipboard.writeText(rssFeedUrl);
      setCopiedRss(true);
      window.setTimeout(() => setCopiedRss(false), 1800);
    } catch {
      setCopiedRss(true);
      window.setTimeout(() => setCopiedRss(false), 1800);
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      <div className="kural-panel">
        <div className="kural-panel-head">
          <h2 className="kural-panel-title">Cadence-Honest Smart Pacing</h2>
          <span className="kural-mono" style={{ fontSize: '12px', color: 'var(--jade)', fontWeight: 500 }}>
            Silero VAD + Pitch-Safe Ramp ($0)
          </span>
        </div>

        {/* 3-Cell Tabular Metrics Band */}
        <div className="pace-metrics-band">
          <div className="pace-metric-cell">
            <div style={{ fontSize: '12px', color: 'var(--ink-muted)', marginBottom: '4px' }}>
              Original duration
            </div>
            <div className="kural-mono" style={{ fontSize: '20px', fontWeight: 600, letterSpacing: '-0.02em' }}>
              {formatDuration(estimate.original_sec)}
            </div>
          </div>
          <div className="pace-metric-cell">
            <div style={{ fontSize: '12px', color: 'var(--ink-muted)', marginBottom: '4px' }}>
              Smart paced
            </div>
            <div
              className="kural-mono"
              style={{ fontSize: '20px', fontWeight: 600, letterSpacing: '-0.02em', color: 'var(--jade)' }}
            >
              {formatDuration(estimate.paced_sec)}
            </div>
          </div>
          <div className="pace-metric-cell">
            <div style={{ fontSize: '12px', color: 'var(--ink-muted)', marginBottom: '4px' }}>
              Dead air trimmed
            </div>
            <div className="kural-mono" style={{ fontSize: '20px', fontWeight: 600, letterSpacing: '-0.02em' }}>
              -{estimate.saved_pct}% ({savedLabel})
            </div>
          </div>
        </div>

        {/* Listen & Compare Audio Bar (flush row above sliders) */}
        <div
          style={{
            padding: '14px 18px',
            borderTop: '1px solid var(--border)',
            borderBottom: '1px solid var(--border)',
            background: 'var(--ground)',
            display: 'flex',
            flexDirection: 'column',
            gap: '10px',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: '10px',
              flexWrap: 'wrap',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <button
                type="button"
                className="kural-btn-outline"
                disabled={!hasAnyAudio}
                onClick={onTogglePlay}
              >
                {playing ? <Pause size={14} aria-hidden="true" /> : <Play size={14} aria-hidden="true" />}
                {playing ? 'Pause audio' : 'Play paced audio'}
              </button>

              <div role="group" aria-label="Playback audio mode" style={{ display: 'inline-flex', gap: '6px', flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="kural-btn-outline"
                  disabled={!hasPacedAudio}
                  aria-pressed={audioMode === 'paced'}
                  onClick={() => onAudioModeChange('paced')}
                  style={{
                    minHeight: '34px',
                    padding: '4px 10px',
                    fontSize: '12px',
                    background: audioMode === 'paced' ? 'var(--accent-soft)' : undefined,
                    borderColor: audioMode === 'paced' ? 'var(--accent)' : undefined,
                  }}
                >
                  Smart Paced (Car M4A)
                </button>
                <button
                  type="button"
                  className="kural-btn-outline"
                  disabled={!hasOriginalAudio}
                  aria-pressed={audioMode === 'live_pace'}
                  onClick={() => onAudioModeChange('live_pace')}
                  style={{
                    minHeight: '34px',
                    padding: '4px 10px',
                    fontSize: '12px',
                    background: audioMode === 'live_pace' ? 'var(--accent-soft)' : undefined,
                    borderColor: audioMode === 'live_pace' ? 'var(--accent)' : undefined,
                  }}
                >
                  Live Pace (Sliders)
                </button>
                <button
                  type="button"
                  className="kural-btn-outline"
                  disabled={!hasOriginalAudio}
                  aria-pressed={audioMode === 'original'}
                  onClick={() => onAudioModeChange('original')}
                  style={{
                    minHeight: '34px',
                    padding: '4px 10px',
                    fontSize: '12px',
                    background: audioMode === 'original' ? 'var(--accent-soft)' : undefined,
                    borderColor: audioMode === 'original' ? 'var(--accent)' : undefined,
                  }}
                >
                  Original
                </button>
              </div>
            </div>

            <span className="kural-mono" style={{ fontSize: '12px', color: 'var(--jade)', fontWeight: 500 }}>
              {hasAnyAudio ? activeBadge : 'No audio cached yet'}
            </span>
          </div>

          {hasAnyAudio ? (
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <span className="kural-mono" style={{ fontSize: '12px', color: 'var(--ink-secondary)', minWidth: '40px' }}>
                {formatTimestamp(Math.round(currentSec * 1000))}
              </span>
              <input
                type="range"
                className="kural-range"
                aria-label="Seek paced audio position"
                min={0}
                max={effectiveDuration > 0 ? effectiveDuration : 1}
                step={0.1}
                disabled={effectiveDuration <= 0}
                value={Math.min(currentSec, effectiveDuration > 0 ? effectiveDuration : 1)}
                onChange={(e) => onSeekSec(Number(e.target.value))}
                style={{ flex: 1 }}
              />
              <span className="kural-mono" style={{ fontSize: '12px', color: 'var(--ink-secondary)', minWidth: '40px', textAlign: 'right' }}>
                {formatTimestamp(Math.round(effectiveDuration * 1000))}
              </span>
            </div>
          ) : (
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: '10px',
                flexWrap: 'wrap',
                fontSize: '12.5px',
                color: 'var(--ink-secondary)',
              }}
            >
              <span>
                No source audio or rendered Car M4A is cached for this talk yet. Upload an audio/video file (up to 50 MB) or pair your Mac M4 Pro daemon to listen.
              </span>
              {onUploadAudio && (
                <>
                  <input
                    ref={uploadInputRef}
                    type="file"
                    accept="audio/*,video/*"
                    hidden
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      e.target.value = '';
                      if (file) onUploadAudio(file);
                    }}
                  />
                  <button
                    type="button"
                    className="kural-btn-outline"
                    disabled={uploadingAudio}
                    onClick={() => uploadInputRef.current?.click()}
                  >
                    <Upload size={14} aria-hidden="true" />
                    {uploadingAudio ? 'Uploading…' : 'Upload audio/video'}
                  </button>
                </>
              )}
            </div>
          )}
        </div>

        {/* Registered Dual-Baseline VAD Timeline */}
        <div style={{ padding: '18px' }}>
          <VadCadenceRibbon
            pacing={pacing}
            origSec={origDurationSec}
            activeSegmentIdx={activeSegmentIdx}
          />
        </div>

        {/* Fine-Grained Pacing Sliders */}
        <div
          style={{
            padding: '18px',
            borderTop: '1px solid var(--border)',
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
            gap: '18px',
          }}
        >
          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px', fontWeight: 500 }}>
              <label htmlFor="pace-pause-floor">Pause floor threshold</label>
              <span className="kural-mono">{(pacing.pause_floor_ms / 1000).toFixed(2)}s</span>
            </div>
            <input
              id="pace-pause-floor"
              className="kural-range"
              type="range"
              min={150}
              max={500}
              step={50}
              value={pacing.pause_floor_ms}
              onChange={(e) =>
                onPacingChange({ ...pacing, pause_floor_ms: Number(e.target.value) })
              }
            />
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px', fontWeight: 500 }}>
              <label htmlFor="pace-breath-pad">Preserved breath padding</label>
              <span className="kural-mono">{pacing.breath_pad_ms}ms</span>
            </div>
            <input
              id="pace-breath-pad"
              className="kural-range"
              type="range"
              min={40}
              max={160}
              step={20}
              value={pacing.breath_pad_ms}
              onChange={(e) =>
                onPacingChange({ ...pacing, breath_pad_ms: Number(e.target.value) })
              }
            />
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '13px', fontWeight: 500 }}>
              <label htmlFor="pace-base-speed">Base speech tempo</label>
              <span className="kural-mono">{pacing.base_speed.toFixed(2)}x</span>
            </div>
            <input
              id="pace-base-speed"
              className="kural-range"
              type="range"
              min={0.9}
              max={1.75}
              step={0.05}
              value={pacing.base_speed}
              onChange={(e) =>
                onPacingChange({ ...pacing, base_speed: Number(e.target.value) })
              }
            />
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            <label htmlFor="pace-stretch-engine" style={{ fontSize: '13px', fontWeight: 500 }}>
              Time-stretch engine
            </label>
            <select
              id="pace-stretch-engine"
              className="kural-select"
              value={pacing.stretch_engine}
              onChange={(e) =>
                onPacingChange({
                  ...pacing,
                  stretch_engine: e.target.value as StretchEngine,
                })
              }
            >
              <option value="sonic">sonic (crisp speech formants)</option>
              <option value="signalsmith">signalsmith-stretch (tambura / music safe)</option>
            </select>
          </div>

          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: '12px',
            }}
          >
            <div>
              <div style={{ fontSize: '13px', fontWeight: 500 }}>
                Tier C adaptive syllable curve
              </div>
              <div style={{ fontSize: '12px', color: 'var(--ink-muted)' }}>
                Speeds slow pauses, calms rapid Sanskrit verses ({pacing.target_syllables_per_sec.toFixed(1)} syl/s)
              </div>
            </div>
            <Switch.Root
              className="kural-switch"
              checked={pacing.adaptive_curve_enabled}
              aria-label="Toggle adaptive syllable curve"
              onCheckedChange={(checked) =>
                onPacingChange({ ...pacing, adaptive_curve_enabled: checked })
              }
            >
              <Switch.Thumb className="kural-switch-thumb" />
            </Switch.Root>
          </div>
        </div>

        {/* Render Actions Row */}
        <div
          style={{
            padding: '16px 18px',
            borderTop: '1px solid var(--border)',
            background: 'var(--ground)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '12px',
            flexWrap: 'wrap',
          }}
        >
          <div style={{ fontSize: '13px', color: 'var(--ink-secondary)' }}>
            {daemonOnline
              ? 'Local M4 Pro daemon online — Car M4A (~15s) & VideoToolbox MP4 (~45s) render at $0.00.'
              : 'Mac daemon offline — Car M4A routes to Hetzner CPU; 1080p MP4 queues until Mac wakes.'}
          </div>
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
            <button type="button" className="kural-btn-outline" onClick={onRenderCarM4a}>
              <Headphones size={15} />
              Render Car M4A (-16 LUFS)
            </button>
            <button type="button" className="kural-btn-outline" onClick={onRenderPacedMp4}>
              <Film size={15} />
              Render Paced MP4
            </button>
            <button type="button" className="kural-btn-outline" onClick={onOpenCarListen}>
              <Car size={15} />
              Car Listen
            </button>
          </div>
        </div>
      </div>

      {/* Private Podcast RSS Feed & Recent Renders */}
      <div className="kural-panel">
        <div className="kural-panel-head">
          <h3 className="kural-panel-title" style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
            <Rss size={15} aria-hidden="true" />
            Private Podcast RSS Feed (CarPlay / Overcast / Pocket Casts)
          </h3>
          <div className="kural-mono" style={{ display: 'flex', gap: '12px', fontSize: '11.5px', color: 'var(--ink-muted)' }}>
            <span>HTTP 206 Range</span>
            <span>-16 LUFS</span>
          </div>
        </div>

        <div style={{ padding: '16px 18px', display: 'flex', flexDirection: 'column', gap: '14px' }}>
          <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
            <input
              type="text"
              readOnly
              value={rssFeedUrl}
              aria-label="Private podcast RSS URL"
              className="kural-field kural-mono"
              style={{ flex: 1, minWidth: '220px', fontSize: '12.5px', background: 'var(--ground)' }}
            />
            <button type="button" className="kural-btn-outline" onClick={copyRssUrl}>
              {copiedRss ? <Check size={14} /> : <Copy size={14} />}
              {copiedRss ? 'Copied' : 'Copy RSS'}
            </button>
            <button type="button" className="kural-btn-outline" onClick={onRotateRss}>
              <RefreshCw size={14} />
              Rotate token
            </button>
          </div>

          {renderJobs.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', borderTop: '1px solid var(--border)', paddingTop: '12px' }}>
              <div style={{ fontSize: '12px', fontWeight: 600, color: 'var(--ink-muted)', marginBottom: '6px' }}>
                Rendered artifacts
              </div>
              {renderJobs.map((job) => {
                const isPlayable = job.status === 'completed' && Boolean(job.output_path);
                const mediaHref = isPlayable && mediaUrlForJob ? mediaUrlForJob(job) : null;
                return (
                  <div
                    key={job.id}
                    style={{
                      padding: '10px 0',
                      borderBottom: '1px solid var(--border)',
                      display: 'grid',
                      gridTemplateColumns: 'minmax(0, 1fr) auto auto auto',
                      gap: '12px',
                      alignItems: 'center',
                      fontSize: '13px',
                    }}
                  >
                    <div>
                      <div style={{ fontWeight: 500 }}>
                        {job.job_type === 'car_m4a' ? 'Car M4A (-16 LUFS)' : 'Pause-Cut 1080p MP4'}
                      </div>
                      <div style={{ fontSize: '12px', color: 'var(--ink-muted)' }}>
                        {job.compute_target === 'local_daemon' ? 'M4 Pro Daemon' : 'Hetzner CPU'}
                      </div>
                    </div>
                    <span className="kural-mono" style={{ fontSize: '12px', color: 'var(--ink-secondary)' }}>
                      {job.status === 'completed' && job.output_duration_sec
                        ? formatDuration(job.output_duration_sec)
                        : `${job.progress_pct}%`}
                    </span>
                    <div style={{ display: 'flex', gap: '6px', alignItems: 'center' }}>
                      {isPlayable && onPlayArtifact && (
                        <button
                          type="button"
                          className="kural-btn-outline"
                          style={{ minHeight: '32px', padding: '4px 10px', fontSize: '12px' }}
                          onClick={() => onPlayArtifact(job)}
                        >
                          <Play size={12} aria-hidden="true" />
                          {activeMediaJobId === job.id ? 'Loaded' : 'Play'}
                        </button>
                      )}
                      {mediaHref && (
                        <a
                          href={mediaHref}
                          download
                          className="kural-btn-outline"
                          style={{
                            minHeight: '32px',
                            padding: '4px 10px',
                            fontSize: '12px',
                            textDecoration: 'none',
                          }}
                        >
                          <Download size={12} aria-hidden="true" />
                          Save
                        </a>
                      )}
                    </div>
                    <span
                      className={
                        job.status === 'failed' || job.status === 'waiting_daemon'
                          ? 'kural-badge-exception'
                          : 'kural-mono'
                      }
                      style={
                        job.status === 'completed'
                          ? { fontSize: '12px', color: 'var(--jade)', fontWeight: 500 }
                          : { fontSize: '12px' }
                      }
                    >
                      {job.status}
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
