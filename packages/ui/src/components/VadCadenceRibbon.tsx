import { useMemo } from 'react';
import { estimatePacedDuration, type PacingConfig } from '@kural/shared-types';

interface VadPatternSegment {
  type: 'speech' | 'breath' | 'cut';
  weight: number;
  speechIndex?: number;
}

const SAMPLE_VAD_PATTERN: VadPatternSegment[] = [
  { type: 'speech', weight: 14, speechIndex: 0 },
  { type: 'breath', weight: 2 },
  { type: 'cut', weight: 8 },
  { type: 'speech', weight: 18, speechIndex: 1 },
  { type: 'breath', weight: 2.5 },
  { type: 'cut', weight: 11 },
  { type: 'speech', weight: 15, speechIndex: 2 },
  { type: 'breath', weight: 2 },
  { type: 'cut', weight: 9 },
  { type: 'speech', weight: 16, speechIndex: 3 },
  { type: 'breath', weight: 2 },
  { type: 'cut', weight: 7 },
  { type: 'speech', weight: 13, speechIndex: 4 },
];

export interface VadCadenceRibbonProps {
  pacing: Pick<
    PacingConfig,
    'pause_floor_ms' | 'breath_pad_ms' | 'filler_trim_enabled' | 'base_speed'
  >;
  origSec?: number;
  activeSegmentIdx?: number;
  compact?: boolean;
}

export function VadCadenceRibbon({
  pacing,
  origSec = 5040,
  activeSegmentIdx = 1,
  compact = false,
}: VadCadenceRibbonProps) {
  const estimate = useMemo(
    () => estimatePacedDuration(origSec, pacing),
    [origSec, pacing],
  );

  const pauseFloorSec = pacing.pause_floor_ms / 1000;
  const cutFactor = Math.max(0.14, (pauseFloorSec - 0.1) * 1.15);
  const breathFactor = pacing.breath_pad_ms / 80;
  const compressedExcerptSec = (60 * (1 - estimate.saved_pct / 100)).toFixed(1);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: compact ? '10px' : '16px' }}>
      {!compact && (
        <div className="kural-vad-legend">
          <span className="kural-vad-legend-item">
            <span className="kural-vad-swatch kural-vad-swatch-speech" />
            Spoken phrase
          </span>
          <span className="kural-vad-legend-item">
            <span className="kural-vad-swatch kural-vad-swatch-breath" />
            Preserved breath margin
          </span>
          <span className="kural-vad-legend-item">
            <span className="kural-vad-swatch kural-vad-swatch-cut" />
            Cut dead air
          </span>
        </div>
      )}

      {!compact && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              fontSize: '12px',
              color: 'var(--ink-secondary)',
            }}
          >
            <span>Original speech cadence (60s excerpt)</span>
            <span className="kural-mono">60.0s</span>
          </div>
          <div
            className="kural-vad-ribbon"
            role="img"
            aria-label="Original speech cadence waveform with dead air and breath spans"
          >
            {SAMPLE_VAD_PATTERN.map((seg, i) => {
              const isActive =
                seg.type === 'speech' && seg.speechIndex === activeSegmentIdx % 5;
              return (
                <div
                  key={`orig-${i}`}
                  className={`kural-vad-seg ${seg.type} ${isActive ? 'is-active' : ''}`}
                  style={{ flex: seg.weight }}
                />
              );
            })}
          </div>
        </div>
      )}

      <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            fontSize: '12px',
            color: 'var(--ink-secondary)',
          }}
        >
          <span>
            {compact ? 'Compressed cadence' : 'Compressed output (aligned baseline)'}
          </span>
          <span className="kural-mono" style={{ color: 'var(--jade)', fontWeight: 600 }}>
            {compressedExcerptSec}s (-{estimate.saved_pct}%)
          </span>
        </div>
        <div
          className="kural-vad-ribbon"
          style={compact ? { height: '34px' } : undefined}
          role="img"
          aria-label={`Compressed output cadence reducing 60 seconds to ${compressedExcerptSec} seconds`}
        >
          {SAMPLE_VAD_PATTERN.map((seg, i) => {
            const isActive =
              seg.type === 'speech' && seg.speechIndex === activeSegmentIdx % 5;
            let weight = seg.weight;
            let cls: string = seg.type;
            if (seg.type === 'cut') {
              weight = Math.max(1.2, seg.weight * cutFactor);
              cls = 'cut-trimmed';
            } else if (seg.type === 'breath') {
              weight = Math.max(1.5, seg.weight * breathFactor);
            }
            return (
              <div
                key={`comp-${i}`}
                className={`kural-vad-seg ${cls} ${isActive ? 'is-active' : ''}`}
                style={{ flex: Number(weight.toFixed(2)) }}
              />
            );
          })}
        </div>
      </div>
    </div>
  );
}
