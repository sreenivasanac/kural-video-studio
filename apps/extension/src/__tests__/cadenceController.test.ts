import { describe, expect, it } from 'vitest';
import {
  buildSpeechIntervalsFromSegments,
  CadenceController,
  clampPacingSettings,
  isTimeInSpeech,
} from '../content/livePacer';
import type { TranscriptSegment } from '../types';

describe('CadenceController (3-state live smart pacing)', () => {
  it('holds base_speed during SPEECH and preserves breath during BREATH_HOLD', () => {
    const ctrl = new CadenceController({
      enabled: true,
      base_speed: 1.2,
      pause_floor_ms: 220,
      silence_speed: 2.6,
      ramp_up_ms: 80,
      ramp_down_ms: 40,
    });

    // Active speech stays at base_speed
    const s1 = ctrl.step({ speechProb: 0.9, dtMs: 32 });
    expect(s1.mode).toBe('SPEECH');
    expect(s1.currentRate).toBe(1.2);

    // Silence shorter than pause_floor_ms stays in BREATH_HOLD at base_speed
    const b1 = ctrl.step({ speechProb: 0.05, dtMs: 100 });
    expect(b1.mode).toBe('BREATH_HOLD');
    expect(b1.currentRate).toBe(1.2);
    expect(b1.targetRate).toBe(1.2);

    const b2 = ctrl.step({ speechProb: 0.05, dtMs: 100 });
    expect(b2.mode).toBe('BREATH_HOLD');
    expect(b2.silenceMs).toBe(200);
    expect(b2.currentRate).toBe(1.2);
  });

  it('smoothly ramps up over 80 ms once silence exceeds pause_floor_ms', () => {
    const ctrl = new CadenceController({
      enabled: true,
      base_speed: 1.2,
      pause_floor_ms: 200,
      silence_speed: 2.8,
      ramp_up_ms: 80,
      ramp_down_ms: 40,
    });

    // Reach pause floor boundary (200 ms)
    ctrl.step({ speechProb: 0.0, dtMs: 180 });
    // Next 40 ms crosses floor -> SILENCE_RAMP halfway (40 / 80 ms = +0.8x from 1.2x -> 2.0x)
    const midRamp = ctrl.step({ speechProb: 0.0, dtMs: 40 });
    expect(midRamp.mode).toBe('SILENCE_RAMP');
    expect(midRamp.targetRate).toBe(2.8);
    expect(midRamp.currentRate).toBeCloseTo(2.0, 2);

    // Another 40 ms completes the 80 ms ramp to 2.8x
    const fullRamp = ctrl.step({ speechProb: 0.0, dtMs: 40 });
    expect(fullRamp.mode).toBe('SILENCE_RAMP');
    expect(fullRamp.currentRate).toBeCloseTo(2.8, 2);
  });

  it('rapidly ramps down over 40 ms on speech onset to protect initial consonants', () => {
    const ctrl = new CadenceController({
      enabled: true,
      base_speed: 1.2,
      pause_floor_ms: 150,
      silence_speed: 2.8,
      ramp_up_ms: 80,
      ramp_down_ms: 40,
    });

    // Drive fully into SILENCE_RAMP
    ctrl.step({ speechProb: 0.0, dtMs: 150 });
    ctrl.step({ speechProb: 0.0, dtMs: 80 });
    expect(ctrl.getSnapshot().currentRate).toBeCloseTo(2.8, 2);

    // Speech resumes: after 20 ms (half of 40 ms ramp-down), drops halfway from 2.8 -> 2.0
    const onsetHalf = ctrl.step({ speechProb: 0.95, dtMs: 20 });
    expect(onsetHalf.mode).toBe('SPEECH');
    expect(onsetHalf.silenceMs).toBe(0);
    expect(onsetHalf.currentRate).toBeCloseTo(2.0, 2);

    // After another 20 ms, back cleanly at 1.2x
    const onsetDone = ctrl.step({ speechProb: 0.95, dtMs: 20 });
    expect(onsetDone.currentRate).toBeCloseTo(1.2, 2);
  });

  it('clamps settings into safe DESIGN_PLAN bounds and resets to 1.0x when disabled', () => {
    const clamped = clampPacingSettings({
      enabled: true,
      base_speed: 3.5,
      pause_floor_ms: 0,
      silence_speed: 9.0,
    });
    expect(clamped.base_speed).toBe(1.75);
    expect(clamped.pause_floor_ms).toBe(150);
    expect(clamped.silence_speed).toBe(4.0);

    const ctrl = new CadenceController({ enabled: true, base_speed: 1.35 });
    expect(ctrl.getSnapshot().currentRate).toBe(1.35);

    ctrl.updateSettings({ enabled: false });
    const disabledSnap = ctrl.step({ speechProb: 0.0, dtMs: 500 });
    expect(disabledSnap.mode).toBe('SPEECH');
    expect(disabledSnap.currentRate).toBe(1.0);
  });
});

describe('Timeline Map Fallback helpers', () => {
  it('merges nearby word/segment intervals and checks speech boundaries with breath padding', () => {
    const segments: TranscriptSegment[] = [
      {
        id: 's0',
        seq: 0,
        start_ms: 1000,
        end_ms: 3000,
        text_codemix: 'First phrase',
        words_json: [
          { w: 'First', s: 1000, e: 1400 },
          { w: 'phrase', s: 1440, e: 2200 },
        ],
      },
      {
        id: 's1',
        seq: 1,
        start_ms: 5000,
        end_ms: 7000,
        text_codemix: 'Second phrase',
      },
    ];

    const intervals = buildSpeechIntervalsFromSegments(segments);
    expect(intervals).toEqual([
      { startMs: 1000, endMs: 2200 },
      { startMs: 5000, endMs: 7000 },
    ]);

    expect(isTimeInSpeech(1500, intervals, 80)).toBe(true);
    // Within 80ms breath padding of 2200ms end
    expect(isTimeInSpeech(2260, intervals, 80)).toBe(true);
    // Dead air gap at 3500ms
    expect(isTimeInSpeech(3500, intervals, 80)).toBe(false);
    // Approaching second phrase within 80ms breath padding
    expect(isTimeInSpeech(4940, intervals, 80)).toBe(true);
  });
});
