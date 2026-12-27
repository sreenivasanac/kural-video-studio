import { Pause, Play } from 'lucide-react';
import {
  formatDuration,
  formatTimestamp,
  type ScriptView,
  type TranscriptSegment,
} from '@kural/shared-types';
import { getSegmentText } from '@kural/ui';

export const CAR_SPEED_LABELS = ['1.0x Paced', '1.15x Brisk', '1.3x Crisp'] as const;
export const CAR_SPEED_RATES = [1.0, 1.15, 1.3] as const;
const SCRIPT_CYCLE: ScriptView[] = ['codemix', 'native', 'translit', 'english'];

export interface CarListenViewProps {
  title: string;
  speaker: string;
  segments: TranscriptSegment[];
  activeSegmentIdx: number;
  onSelectSegment: (idx: number) => void;
  script: ScriptView;
  onScriptChange: (script: ScriptView) => void;
  playing: boolean;
  onTogglePlay: () => void;
  onSkipBack: () => void;
  onSkipForward: () => void;
  pacedSec: number;
  savedPct: number;
  speedPresetIdx: number;
  onCycleSpeed: () => void;
  hasAudio: boolean;
  audioLabel: string;
  currentSec: number;
  durationSec: number;
  onSeekSec: (sec: number) => void;
  onOpenPace?: () => void;
}

export function CarListenView({
  title,
  speaker,
  segments,
  activeSegmentIdx,
  onSelectSegment,
  script,
  onScriptChange,
  playing,
  onTogglePlay,
  onSkipBack,
  onSkipForward,
  pacedSec,
  savedPct,
  speedPresetIdx,
  onCycleSpeed,
  hasAudio,
  audioLabel,
  currentSec,
  durationSec,
  onSeekSec,
  onOpenPace,
}: CarListenViewProps) {
  const start = Math.max(0, activeSegmentIdx - 1);
  const end = Math.min(segments.length, start + 3);
  const visible = segments.slice(start, end);
  const effectiveDur = durationSec > 0 ? durationSec : pacedSec;

  function cycleScript() {
    const next = SCRIPT_CYCLE[(SCRIPT_CYCLE.indexOf(script) + 1) % SCRIPT_CYCLE.length];
    onScriptChange(next);
  }

  return (
    <div style={{ padding: '12px 16px 36px', display: 'flex', justifyContent: 'center' }}>
      <div className="car-deck" role="region" aria-label="Car Listen Mode">
        <div
          style={{
            display: 'flex',
            alignItems: 'flex-start',
            justifyContent: 'space-between',
            gap: '12px',
          }}
        >
          <div style={{ minWidth: 0 }}>
            <h2 style={{ margin: 0, fontSize: '17px', fontWeight: 600, lineHeight: 1.3 }}>
              {title}
            </h2>
            <div style={{ fontSize: '13px', color: 'var(--rail-muted)', marginTop: '2px' }}>
              {speaker}
            </div>
            <div style={{ fontSize: '12px', color: 'var(--rail-muted)', marginTop: '4px' }}>
              Hands-free driving player · {hasAudio ? audioLabel : 'no audio cached yet'}
            </div>
          </div>
          <span className="kural-badge-sample-rail">Car Listen</span>
        </div>

        {/* Missing-audio callout so Car Listen never pretends to play silently */}
        {!hasAudio && (
          <div
            role="status"
            style={{
              padding: '12px 14px',
              borderRadius: 'var(--radius-md)',
              border: '1px solid rgba(255, 255, 255, 0.2)',
              background: 'rgba(255, 255, 255, 0.08)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: '10px',
              flexWrap: 'wrap',
              fontSize: '12.5px',
            }}
          >
            <span>No audio file is cached for this discourse yet.</span>
            {onOpenPace && (
              <button type="button" className="car-pill is-accent" onClick={onOpenPace}>
                Open Pace to Render or Upload
              </button>
            )}
          </div>
        )}

        {/* Brink-inspired Spotlight Active Prose */}
        <div
          style={{
            display: 'flex',
            flexDirection: 'column',
            gap: '10px',
            padding: '4px 2px',
            minHeight: '210px',
            justifyContent: 'center',
          }}
        >
          {visible.map((seg, offset) => {
            const idx = start + offset;
            const isActive = idx === activeSegmentIdx;
            return (
              <button
                key={seg.id}
                type="button"
                className={`car-line ${isActive ? 'is-active' : ''}`}
                aria-current={isActive ? 'true' : undefined}
                onClick={() => onSelectSegment(idx)}
              >
                {getSegmentText(seg, script)}
              </button>
            );
          })}
        </div>

        {/* >= 44px Quick Controls */}
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          <button
            type="button"
            className="car-pill is-accent"
            onClick={onCycleSpeed}
          >
            {CAR_SPEED_LABELS[speedPresetIdx % CAR_SPEED_LABELS.length]}
          </button>
          <button type="button" className="car-pill" onClick={cycleScript}>
            Script: {script[0].toUpperCase() + script.slice(1)}
          </button>
          <span className="car-pill kural-mono" style={{ cursor: 'default' }}>
            -{savedPct}% saved
          </span>
        </div>

        {/* Scrub Bar */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              fontSize: '12px',
              color: 'var(--rail-muted)',
            }}
          >
            <span className="kural-mono">
              {formatTimestamp(Math.round(currentSec * 1000))}
            </span>
            <span className="kural-mono">{formatDuration(Math.round(effectiveDur))} paced</span>
          </div>
          <input
            type="range"
            className="kural-range"
            aria-label="Seek car playback position"
            min={0}
            max={effectiveDur > 0 ? effectiveDur : 1}
            step={0.1}
            disabled={!hasAudio || durationSec <= 0}
            value={Math.min(currentSec, effectiveDur > 0 ? effectiveDur : 1)}
            onChange={(e) => onSeekSec(Number(e.target.value))}
            style={{ width: '100%' }}
          />
        </div>

        {/* >= 62px Thumb Transport Controls */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            gap: '16px',
            paddingTop: '6px',
          }}
        >
          <button
            type="button"
            className="car-skip-btn kural-mono"
            disabled={!hasAudio}
            onClick={onSkipBack}
            aria-label="Skip back 15 seconds"
          >
            -15s
          </button>
          <button
            type="button"
            className="car-play-btn"
            disabled={!hasAudio}
            onClick={onTogglePlay}
            style={!hasAudio ? { opacity: 0.45, cursor: 'not-allowed' } : undefined}
            aria-label={playing ? 'Pause playback' : 'Play playback'}
          >
            {playing ? <Pause size={28} /> : <Play size={28} style={{ marginLeft: '3px' }} />}
          </button>
          <button
            type="button"
            className="car-skip-btn kural-mono"
            disabled={!hasAudio}
            onClick={onSkipForward}
            aria-label="Skip forward 30 seconds"
          >
            +30s
          </button>
        </div>
      </div>
    </div>
  );
}
