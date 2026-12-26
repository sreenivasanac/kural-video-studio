import React from 'react';
import type { ActiveVideoPayload, PacerState, PacingSettings } from '../../types';
import { calculateTimeSaved } from '../../shared/routing';

interface PaceTabProps {
  video: ActiveVideoPayload;
  settings: PacingSettings;
  pacerState: PacerState;
  onUpdatePacing: (patch: Partial<PacingSettings>) => void;
}

const PACE_PRESETS: Array<{
  label: string;
  base_speed: number;
  pause_floor_ms: number;
  silence_speed: number;
}> = [
  { label: 'Calm 1.10x', base_speed: 1.1, pause_floor_ms: 280, silence_speed: 2.2 },
  { label: 'Balanced 1.20x', base_speed: 1.2, pause_floor_ms: 220, silence_speed: 2.6 },
  { label: 'Crisp 1.40x', base_speed: 1.4, pause_floor_ms: 180, silence_speed: 3.1 },
];

export const PaceTab: React.FC<PaceTabProps> = ({
  video,
  settings,
  pacerState,
  onUpdatePacing,
}) => {
  const effectiveDur = video.durationSec > 0 ? video.durationSec : 5040;
  const savings = calculateTimeSaved(effectiveDur, settings, video.segments);
  const pauseFloorSec = (settings.pause_floor_ms / 1000).toFixed(2);
  const cutFlex = Math.max(1.2, ((settings.pause_floor_ms - 100) / 400) * 6);

  return (
    <>
      {/* Master $0 Live Smart-Pacing Toggle */}
      <section
        className={`pace-hero ${settings.enabled ? '' : 'off'}`}
        aria-label="Live smart pacing control"
      >
        <div>
          <div className="pace-hero-title">Live Smart Pacing ($0)</div>
          <div className="pace-hero-sub">
            {settings.enabled
              ? 'Active on video tab with pitch preserved'
              : 'Off — toggle to pace dead air live'}
          </div>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={settings.enabled}
          aria-label="Toggle live smart pacing"
          className="toggle-switch"
          onClick={() => onUpdatePacing({ enabled: !settings.enabled })}
        />
      </section>

      {/* Dynamic Tabular Time-Saved Readout */}
      <section className="savings-banner" aria-live="polite">
        <div className="section-label">Estimated Listening Time</div>
        <div className="savings-main mono">{savings.formattedSummary}</div>
        <div className="control-hint">
          Preserves {pauseFloorSec}s natural breath margin with 80ms / 40ms ramps
        </div>
      </section>

      {/* Live 3-State Cadence Status Indicator */}
      <section className="cadence-status-card" aria-label="Live cadence state">
        <div className="cadence-telemetry">
          <span className="section-label">Live Cadence State</span>
          <span className="mono" style={{ fontWeight: 600, color: 'var(--ink)' }}>
            {settings.enabled ? `${pacerState.currentRate.toFixed(2)}x` : '1.00x'}
          </span>
        </div>

        <div className="cadence-states-row" role="status" aria-live="polite">
          <div
            className={`cadence-state-pill mono ${
              settings.enabled && pacerState.mode === 'SPEECH' ? 'active-speech' : ''
            }`}
          >
            SPEECH
          </div>
          <div
            className={`cadence-state-pill mono ${
              settings.enabled && pacerState.mode === 'BREATH_HOLD' ? 'active-breath' : ''
            }`}
          >
            BREATH_HOLD
          </div>
          <div
            className={`cadence-state-pill mono ${
              settings.enabled && pacerState.mode === 'SILENCE_RAMP' ? 'active-silence' : ''
            }`}
          >
            SILENCE_RAMP
          </div>
        </div>

        {/* Mini Cadence Ribbon */}
        <div className="vad-ribbon" aria-hidden="true">
          <div className="vad-seg speech" style={{ flex: 14 }} />
          <div className="vad-seg breath" style={{ flex: 2.5 }} />
          <div className="vad-seg cut" style={{ flex: cutFlex }} />
          <div
            className={`vad-seg speech ${settings.enabled ? 'active' : ''}`}
            style={{ flex: 18 }}
          />
          <div className="vad-seg breath" style={{ flex: 2.5 }} />
          <div className="vad-seg cut" style={{ flex: cutFlex }} />
          <div className="vad-seg speech" style={{ flex: 15 }} />
        </div>

        <div className="cadence-telemetry" style={{ fontSize: 11 }}>
          <span>
            Engine:{' '}
            <strong>
              {pacerState.source === 'timeline_fallback'
                ? 'Timeline Map Fallback'
                : pacerState.source === 'webaudio'
                  ? 'WebAudio RMS / VAD'
                  : video.isDemo
                    ? 'Demo Preview'
                    : 'Ready'}
            </strong>
          </span>
          <span className="mono">
            {pacerState.source === 'webaudio'
              ? `VAD ${Math.round(pacerState.speechProb * 100)}%`
              : '$0 local'}
          </span>
        </div>

        {pacerState.taintReason && (
          <div
            className="pill pill-warn"
            style={{ whiteSpace: 'normal', borderRadius: 8, padding: '5px 8px' }}
          >
            {pacerState.taintReason}
          </div>
        )}
      </section>

      {/* Fine-Grained Pacing Sliders */}
      <section className="sliders-card" aria-label="Pacing parameters">
        <div className="preset-row" role="group" aria-label="Pacing presets">
          {PACE_PRESETS.map((preset) => (
            <button
              key={preset.label}
              type="button"
              className="preset-btn mono"
              onClick={() =>
                onUpdatePacing({
                  base_speed: preset.base_speed,
                  pause_floor_ms: preset.pause_floor_ms,
                  silence_speed: preset.silence_speed,
                })
              }
            >
              {preset.label}
            </button>
          ))}
        </div>

        <div className="control-field">
          <div className="control-label-row">
            <label htmlFor="pauseFloorSlider">Pause floor</label>
            <span className="mono">{pauseFloorSec}s</span>
          </div>
          <input
            id="pauseFloorSlider"
            type="range"
            min={150}
            max={500}
            step={10}
            value={settings.pause_floor_ms}
            onChange={(e) =>
              onUpdatePacing({ pause_floor_ms: Number(e.target.value) })
            }
          />
          <span className="control-hint">
            Minimum natural breath kept intact before speeding silence (0.15s–0.50s).
          </span>
        </div>

        <div className="control-field">
          <div className="control-label-row">
            <label htmlFor="baseSpeedSlider">Base speech speed</label>
            <span className="mono">{settings.base_speed.toFixed(2)}x</span>
          </div>
          <input
            id="baseSpeedSlider"
            type="range"
            min={0.85}
            max={1.75}
            step={0.05}
            value={settings.base_speed}
            onChange={(e) =>
              onUpdatePacing({ base_speed: Number(e.target.value) })
            }
          />
          <span className="control-hint">
            Calm spoken rate with pitch preservation locked on (0.85x–1.75x).
          </span>
        </div>

        <div className="control-field">
          <div className="control-label-row">
            <label htmlFor="silenceSpeedSlider">Silence ramp speed</label>
            <span className="mono">{settings.silence_speed.toFixed(1)}x</span>
          </div>
          <input
            id="silenceSpeedSlider"
            type="range"
            min={1.5}
            max={4.0}
            step={0.1}
            value={settings.silence_speed}
            onChange={(e) =>
              onUpdatePacing({ silence_speed: Number(e.target.value) })
            }
          />
          <span className="control-hint">
            Speed applied to dead air past the pause floor (1.5x–4.0x).
          </span>
        </div>
      </section>
    </>
  );
};
