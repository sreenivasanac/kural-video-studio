import { Pause, Play } from 'lucide-react';
import {
  formatDuration,
  formatTimestamp,
  type ScriptView,
  type TranscriptSegment,
} from '@kural/shared-types';
import { getSegmentText } from '@kural/ui';

const CAR_SPEED_PRESETS = ['1.1x Natural', '1.25x Natural', '1.45x Crisp'];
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
}: CarListenViewProps) {
  const start = Math.max(0, activeSegmentIdx - 1);
  const end = Math.min(segments.length, start + 3);
  const visible = segments.slice(start, end);
  const activeSeg = segments[activeSegmentIdx] ?? segments[0];
  const progressPct =
    segments.length > 0 ? Math.round(((activeSegmentIdx + 1) / segments.length) * 100) : 0;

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
          </div>
          <span className="kural-badge-sample-rail">Car Listen</span>
        </div>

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
            {CAR_SPEED_PRESETS[speedPresetIdx % CAR_SPEED_PRESETS.length]}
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
              {activeSeg ? formatTimestamp(activeSeg.start_ms) : '00:00'}
            </span>
            <span className="kural-mono">{formatDuration(pacedSec)} paced</span>
          </div>
          <div
            style={{
              height: '6px',
              borderRadius: 'var(--radius-pill)',
              background: 'rgba(255, 255, 255, 0.16)',
              overflow: 'hidden',
            }}
          >
            <div
              style={{
                height: '100%',
                width: `${progressPct}%`,
                background: 'var(--accent)',
                borderRadius: 'var(--radius-pill)',
                transition: 'width 180ms linear',
              }}
            />
          </div>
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
            onClick={onSkipBack}
            aria-label="Skip back 15 seconds"
          >
            -15s
          </button>
          <button
            type="button"
            className="car-play-btn"
            onClick={onTogglePlay}
            aria-label={playing ? 'Pause playback' : 'Play playback'}
          >
            {playing ? <Pause size={28} /> : <Play size={28} style={{ marginLeft: '3px' }} />}
          </button>
          <button
            type="button"
            className="car-skip-btn kural-mono"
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
