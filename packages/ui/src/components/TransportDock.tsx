import { Car, Pause, Play, RotateCcw, RotateCw } from 'lucide-react';
import { formatDuration } from '@kural/shared-types';

export interface TransportDockProps {
  playing: boolean;
  hasAudio?: boolean;
  onTogglePlay: () => void;
  onSkipBack: () => void;
  onSkipForward: () => void;
  activeTimestamp: string;
  activeSnippet: string;
  origSec: number;
  pacedSec: number;
  savedPct: number;
  progressPct: number;
  carModeActive?: boolean;
  showCarToggle?: boolean;
  onToggleCarMode?: () => void;
  hasLeftRail?: boolean;
}

export function TransportDock({
  playing,
  hasAudio = true,
  onTogglePlay,
  onSkipBack,
  onSkipForward,
  activeTimestamp,
  activeSnippet,
  origSec,
  pacedSec,
  savedPct,
  progressPct,
  carModeActive = false,
  showCarToggle = true,
  onToggleCarMode,
  hasLeftRail = true,
}: TransportDockProps) {
  return (
    <div
      className={`kural-transport ${hasLeftRail ? '' : 'no-rail'}`}
      role="region"
      aria-label="Playback transport"
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 }}>
        <button
          type="button"
          className="kural-icon-btn"
          onClick={onSkipBack}
          aria-label="Skip back 15 seconds"
        >
          <RotateCcw size={16} />
        </button>
        <button
          type="button"
          onClick={onTogglePlay}
          disabled={!hasAudio}
          title={hasAudio ? undefined : 'Upload audio or render a Car M4A to enable playback'}
          aria-label={playing ? 'Pause playback' : 'Play playback'}
          style={{
            width: '44px',
            height: '44px',
            borderRadius: '50%',
            border: 'none',
            background: 'var(--rail-bg)',
            color: 'var(--rail-ink)',
            opacity: hasAudio ? 1 : 0.45,
            cursor: hasAudio ? 'pointer' : 'not-allowed',
            display: 'grid',
            placeItems: 'center',
            flexShrink: 0,
          }}
        >
          {playing ? <Pause size={16} /> : <Play size={16} style={{ marginLeft: '2px' }} />}
        </button>
        <button
          type="button"
          className="kural-icon-btn"
          onClick={onSkipForward}
          aria-label="Skip forward 30 seconds"
        >
          <RotateCw size={16} />
        </button>
      </div>

      <div
        style={{
          flex: 1,
          minWidth: 0,
          display: 'flex',
          flexDirection: 'column',
          gap: '4px',
        }}
      >
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: '10px',
            fontSize: '12px',
            color: 'var(--ink-secondary)',
          }}
        >
          <span
            style={{
              whiteSpace: 'nowrap',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              minWidth: 0,
            }}
          >
            <span className="kural-mono" style={{ fontWeight: 600, color: 'var(--ink)' }}>
              {activeTimestamp}
            </span>
            <span className="kural-transport-snippet"> — {activeSnippet}</span>
          </span>
          <span
            className="kural-mono"
            style={{
              flexShrink: 0,
              whiteSpace: 'nowrap',
              color: 'var(--jade)',
              fontWeight: 600,
            }}
          >
            {formatDuration(origSec)} → {formatDuration(pacedSec)} (-{savedPct}%)
          </span>
        </div>

        <div
          style={{
            height: '6px',
            borderRadius: 'var(--radius-pill)',
            background: 'var(--surface-subtle)',
            overflow: 'hidden',
          }}
        >
          <div
            style={{
              height: '100%',
              width: `${Math.min(100, Math.max(0, progressPct))}%`,
              background: 'var(--accent)',
              borderRadius: 'var(--radius-pill)',
              transition: 'width 180ms linear',
            }}
          />
        </div>
      </div>

      {showCarToggle && onToggleCarMode && (
        <button
          type="button"
          className="kural-btn-outline"
          aria-pressed={carModeActive}
          onClick={onToggleCarMode}
          aria-label="Toggle Car Listen mode"
          style={
            carModeActive
              ? {
                  background: 'var(--rail-bg)',
                  color: 'var(--rail-ink)',
                  borderColor: 'var(--rail-bg)',
                }
              : undefined
          }
        >
          <Car size={15} />
          <span className="kural-transport-car-label">Car</span>
        </button>
      )}
    </div>
  );
}
