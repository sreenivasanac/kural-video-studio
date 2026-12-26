import type {
  CadenceMode,
  PacerAnalysisSource,
  PacerState,
  PacingSettings,
  TranscriptSegment,
} from '../types';
import { DEFAULT_PACING_SETTINGS } from '../types';
import { calculateTimeSaved } from '../shared/routing';

export interface SpeechInterval {
  startMs: number;
  endMs: number;
}

export interface CadenceStepInput {
  speechProb: number;
  dtMs: number;
}

export interface CadenceStepOutput {
  mode: CadenceMode;
  currentRate: number;
  targetRate: number;
  silenceMs: number;
}

/**
 * Clamp pacing settings into DESIGN_PLAN.md §6.1 / §9.2 invariants.
 */
export function clampPacingSettings(
  partial: Partial<PacingSettings>,
  base: PacingSettings = DEFAULT_PACING_SETTINGS
): PacingSettings {
  const merged: PacingSettings = { ...base, ...partial };
  return {
    enabled: Boolean(merged.enabled),
    base_speed: Number(Math.min(1.75, Math.max(0.85, merged.base_speed)).toFixed(2)),
    pause_floor_ms: Math.round(Math.min(500, Math.max(150, merged.pause_floor_ms))),
    breath_pad_ms: Math.round(Math.min(200, Math.max(30, merged.breath_pad_ms))),
    silence_speed: Number(Math.min(4.0, Math.max(1.5, merged.silence_speed)).toFixed(2)),
    vad_threshold: Number(Math.min(0.85, Math.max(0.2, merged.vad_threshold)).toFixed(2)),
    ramp_up_ms: Math.round(Math.min(250, Math.max(20, merged.ramp_up_ms))),
    ramp_down_ms: Math.round(Math.min(150, Math.max(15, merged.ramp_down_ms))),
  };
}

/**
 * Pure, deterministic 3-state cadence controller (`SPEECH` -> `BREATH_HOLD` -> `SILENCE_RAMP`).
 *
 * - Holds `base_speed` during `SPEECH`.
 * - Preserves `pause_floor_ms` (150–500 ms) of natural breath in `BREATH_HOLD` before ramping.
 * - Smoothly ramps up to `silence_speed` over `ramp_up_ms` (80 ms) once silence exceeds pause floor.
 * - Rapidly ramps down to `base_speed` over `ramp_down_ms` (40 ms) on speech onset so initial
 *   consonants in Tamil/Sanskrit/English words are never swallowed.
 */
export class CadenceController {
  private settings: PacingSettings;
  private mode: CadenceMode = 'SPEECH';
  private currentRate = 1.0;
  private targetRate = 1.0;
  private silenceMs = 0;

  constructor(initial?: Partial<PacingSettings>) {
    this.settings = clampPacingSettings(initial ?? {});
    this.currentRate = this.settings.enabled ? this.settings.base_speed : 1.0;
    this.targetRate = this.currentRate;
  }

  getSettings(): PacingSettings {
    return { ...this.settings };
  }

  updateSettings(partial: Partial<PacingSettings>): PacingSettings {
    const wasEnabled = this.settings.enabled;
    this.settings = clampPacingSettings(partial, this.settings);

    if (!this.settings.enabled) {
      this.mode = 'SPEECH';
      this.silenceMs = 0;
      this.targetRate = 1.0;
      this.currentRate = 1.0;
    } else if (!wasEnabled) {
      this.mode = 'SPEECH';
      this.silenceMs = 0;
      this.targetRate = this.settings.base_speed;
      this.currentRate = this.settings.base_speed;
    } else if (this.mode !== 'SILENCE_RAMP') {
      this.targetRate = this.settings.base_speed;
    } else {
      this.targetRate = Math.max(this.settings.base_speed, this.settings.silence_speed);
    }

    return this.getSettings();
  }

  reset(): void {
    this.mode = 'SPEECH';
    this.silenceMs = 0;
    this.targetRate = this.settings.enabled ? this.settings.base_speed : 1.0;
    this.currentRate = this.targetRate;
  }

  getSnapshot(): CadenceStepOutput {
    return {
      mode: this.mode,
      currentRate: this.currentRate,
      targetRate: this.targetRate,
      silenceMs: this.silenceMs,
    };
  }

  step({ speechProb, dtMs }: CadenceStepInput): CadenceStepOutput {
    const safeDt = Math.max(0, dtMs);

    if (!this.settings.enabled) {
      this.mode = 'SPEECH';
      this.silenceMs = 0;
      this.targetRate = 1.0;
      this.currentRate = 1.0;
      return this.getSnapshot();
    }

    const isSpeech = speechProb >= this.settings.vad_threshold;
    const baseSpeed = this.settings.base_speed;
    const silenceSpeed = Math.max(baseSpeed, this.settings.silence_speed);

    if (isSpeech) {
      this.silenceMs = 0;
      this.mode = 'SPEECH';
      this.targetRate = baseSpeed;
    } else {
      this.silenceMs += safeDt;
      if (this.silenceMs < this.settings.pause_floor_ms) {
        this.mode = 'BREATH_HOLD';
        this.targetRate = baseSpeed;
      } else {
        this.mode = 'SILENCE_RAMP';
        this.targetRate = silenceSpeed;
      }
    }

    if (safeDt > 0 && Math.abs(this.targetRate - this.currentRate) > 0.0005) {
      const rampingUp = this.targetRate > this.currentRate;
      const rampDurationMs = rampingUp
        ? this.settings.ramp_up_ms
        : this.settings.ramp_down_ms;
      const fullSpan = Math.max(0.25, silenceSpeed - baseSpeed);
      const maxDelta = (fullSpan / Math.max(1, rampDurationMs)) * safeDt;
      const diff = this.targetRate - this.currentRate;
      if (Math.abs(diff) <= maxDelta) {
        this.currentRate = this.targetRate;
      } else {
        this.currentRate += Math.sign(diff) * maxDelta;
      }
    } else if (safeDt === 0) {
      // Zero-dt step keeps rate bounded without dividing by zero.
      this.currentRate = Math.min(silenceSpeed, Math.max(baseSpeed, this.currentRate));
    }

    this.currentRate = Number(this.currentRate.toFixed(4));
    return this.getSnapshot();
  }
}

/**
 * Convert transcript segments (preferring word-level spans when available) into sorted,
 * merged speech intervals for the Timeline Map Fallback when WebAudio is CORS/DRM tainted.
 */
export function buildSpeechIntervalsFromSegments(
  segments: TranscriptSegment[]
): SpeechInterval[] {
  const raw: SpeechInterval[] = [];

  for (const seg of segments) {
    if (Array.isArray(seg.words_json) && seg.words_json.length > 0) {
      for (const word of seg.words_json) {
        if (word.e > word.s) {
          raw.push({ startMs: word.s, endMs: word.e });
        }
      }
    } else if (seg.end_ms > seg.start_ms) {
      raw.push({ startMs: seg.start_ms, endMs: seg.end_ms });
    }
  }

  if (raw.length === 0) return [];
  raw.sort((a, b) => a.startMs - b.startMs);

  const merged: SpeechInterval[] = [raw[0]];
  for (let i = 1; i < raw.length; i += 1) {
    const curr = raw[i];
    const last = merged[merged.length - 1];
    // Merge intervals closer than 60 ms into continuous speech islands
    if (curr.startMs <= last.endMs + 60) {
      last.endMs = Math.max(last.endMs, curr.endMs);
    } else {
      merged.push({ ...curr });
    }
  }

  return merged;
}

/**
 * Binary-search check whether `timeMs` falls within a padded speech interval.
 */
export function isTimeInSpeech(
  timeMs: number,
  intervals: SpeechInterval[],
  breathPadMs: number
): boolean {
  if (intervals.length === 0) return true;
  let lo = 0;
  let hi = intervals.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const interval = intervals[mid];
    const start = interval.startMs - breathPadMs;
    const end = interval.endMs + breathPadMs;
    if (timeMs < start) {
      hi = mid - 1;
    } else if (timeMs > end) {
      lo = mid + 1;
    } else {
      return true;
    }
  }
  return false;
}

interface AttachedAudioGraph {
  ctx: AudioContext;
  source: MediaElementAudioSourceNode;
  analyser: AnalyserNode;
  buffer: Float32Array<ArrayBuffer>;
}

// WeakMap prevents calling createMediaElementSource twice on the same <video> element.
const videoAudioGraphs = new WeakMap<HTMLVideoElement, AttachedAudioGraph>();

/**
 * Live $0 browser smart-pacing engine attached to the page's `<video>` element.
 * Uses WebAudio RMS/VAD (`MediaElementAudioSourceNode` + `AnalyserNode`) with automatic
 * Timeline Map Fallback whenever CORS or EME/DRM taints the element.
 */
export class LiveVideoPacer {
  private video: HTMLVideoElement | null = null;
  private controller: CadenceController;
  private segments: TranscriptSegment[] = [];
  private speechIntervals: SpeechInterval[] = [];
  private rafId: number | null = null;
  private lastTickMs = 0;
  private lastBroadcastMs = 0;
  private sourceMode: PacerAnalysisSource = 'idle';
  private taintReason: string | null = null;
  private zeroAudioAccumMs = 0;
  private lastRms = 0;
  private lastSpeechProb = 1;
  private onStateChange?: (state: PacerState) => void;

  constructor(
    initial?: Partial<PacingSettings>,
    onStateChange?: (state: PacerState) => void
  ) {
    this.controller = new CadenceController(initial);
    this.onStateChange = onStateChange;
  }

  setSegments(segments: TranscriptSegment[]): void {
    this.segments = segments;
    this.speechIntervals = buildSpeechIntervalsFromSegments(segments);
  }

  attach(video: HTMLVideoElement | null): void {
    if (this.video === video) return;
    this.detach();
    this.video = video;
    if (!video) {
      this.sourceMode = 'idle';
      return;
    }

    this.ensurePitchPreservation(video);

    if (this.controller.getSettings().enabled) {
      this.setupAudioGraphOrFallback(video);
      this.startLoop();
    }
  }

  detach(): void {
    this.stopLoop();
    if (this.video) {
      try {
        this.video.playbackRate = 1.0;
      } catch {
        // Ignore detached media errors
      }
    }
    this.video = null;
    this.sourceMode = 'idle';
    this.zeroAudioAccumMs = 0;
  }

  updateSettings(partial: Partial<PacingSettings>): PacerState {
    const next = this.controller.updateSettings(partial);

    if (!next.enabled) {
      this.stopLoop();
      if (this.video) {
        this.video.playbackRate = 1.0;
      }
      this.sourceMode = 'idle';
    } else if (this.video) {
      this.ensurePitchPreservation(this.video);
      this.setupAudioGraphOrFallback(this.video);
      this.startLoop();
    }

    const state = this.getState();
    this.onStateChange?.(state);
    return state;
  }

  getState(): PacerState {
    const snap = this.controller.getSnapshot();
    const settings = this.controller.getSettings();
    const durationSec =
      this.video && Number.isFinite(this.video.duration) && this.video.duration > 0
        ? this.video.duration
        : 3600;
    const saved = calculateTimeSaved(durationSec, settings, this.segments);

    return {
      enabled: settings.enabled,
      mode: snap.mode,
      currentRate: snap.currentRate,
      targetRate: snap.targetRate,
      rms: Number(this.lastRms.toFixed(4)),
      speechProb: Number(this.lastSpeechProb.toFixed(3)),
      source: settings.enabled ? this.sourceMode : 'idle',
      currentTimeMs: this.video ? Math.round((this.video.currentTime || 0) * 1000) : 0,
      durationMs:
        this.video && Number.isFinite(this.video.duration)
          ? Math.round(this.video.duration * 1000)
          : 0,
      paused: this.video ? this.video.paused : true,
      savedRatio: saved.savedPct / 100,
      taintReason: this.taintReason,
    };
  }

  private ensurePitchPreservation(video: HTMLVideoElement): void {
    video.preservesPitch = true;
    const vendorVideo = video as HTMLVideoElement & {
      webkitPreservesPitch?: boolean;
      mozPreservesPitch?: boolean;
    };
    if ('webkitPreservesPitch' in vendorVideo) {
      vendorVideo.webkitPreservesPitch = true;
    }
    if ('mozPreservesPitch' in vendorVideo) {
      vendorVideo.mozPreservesPitch = true;
    }
  }

  private setupAudioGraphOrFallback(video: HTMLVideoElement): void {
    // DRM / EME streams cannot be inspected via WebAudio — degrade immediately to Timeline Map.
    if (video.mediaKeys) {
      this.sourceMode = 'timeline_fallback';
      this.taintReason = 'DRM/EME protected stream — using transcript timeline map';
      return;
    }

    const existing = videoAudioGraphs.get(video);
    if (existing) {
      if (existing.ctx.state === 'suspended') {
        void existing.ctx.resume().catch(() => {});
      }
      if (this.sourceMode !== 'timeline_fallback') {
        this.sourceMode = 'webaudio';
      }
      return;
    }

    const AudioCtxCtor =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtxCtor) {
      this.sourceMode = 'timeline_fallback';
      this.taintReason = 'WebAudio unavailable — using transcript timeline map';
      return;
    }

    try {
      const ctx = new AudioCtxCtor();
      const source = ctx.createMediaElementSource(video);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      analyser.smoothingTimeConstant = 0.2;
      source.connect(analyser);
      analyser.connect(ctx.destination);

      const buffer = new Float32Array(new ArrayBuffer(analyser.fftSize * 4));
      videoAudioGraphs.set(video, { ctx, source, analyser, buffer });
      this.sourceMode = 'webaudio';
      this.taintReason = null;
      this.zeroAudioAccumMs = 0;

      if (ctx.state === 'suspended') {
        void ctx.resume().catch(() => {});
      }
    } catch (err) {
      this.sourceMode = 'timeline_fallback';
      this.taintReason =
        err instanceof Error
          ? `CORS/WebAudio restricted (${err.name}) — using transcript timeline map`
          : 'CORS restricted — using transcript timeline map';
    }
  }

  private sampleWebAudioSpeechProb(video: HTMLVideoElement, dtMs: number): number | null {
    const graph = videoAudioGraphs.get(video);
    if (!graph) return null;

    if (graph.ctx.state === 'suspended' && !video.paused) {
      void graph.ctx.resume().catch(() => {});
    }

    graph.analyser.getFloatTimeDomainData(graph.buffer);
    let sumSq = 0;
    let zeroCrossings = 0;
    for (let i = 0; i < graph.buffer.length; i += 1) {
      const sample = graph.buffer[i];
      sumSq += sample * sample;
      if (i > 0 && (graph.buffer[i - 1] >= 0) !== (sample >= 0)) {
        zeroCrossings += 1;
      }
    }

    const rms = Math.sqrt(sumSq / graph.buffer.length);
    this.lastRms = rms;

    // Detect silent-zero CORS tainting when video is audibly playing
    if (!video.paused && !video.muted && video.volume > 0.01) {
      if (rms === 0) {
        this.zeroAudioAccumMs += dtMs;
        if (this.zeroAudioAccumMs >= 1200) {
          this.sourceMode = 'timeline_fallback';
          this.taintReason =
            'Cross-origin audio stream silenced by browser — using transcript timeline map';
          return null;
        }
      } else {
        this.zeroAudioAccumMs = 0;
      }
    }

    // Speech-band energy + modest zero-crossing gate separates voice from flat noise floor
    const energyScore = Math.min(1, rms / 0.022);
    const zcrRate = zeroCrossings / graph.buffer.length;
    const zcrBoost = zcrRate > 0.01 && zcrRate < 0.35 ? 1 : 0.7;
    return Math.min(1, Math.max(0, energyScore * zcrBoost));
  }

  private sampleTimelineSpeechProb(video: HTMLVideoElement): number {
    const timeMs = (video.currentTime || 0) * 1000;
    const padMs = this.controller.getSettings().breath_pad_ms;
    if (this.speechIntervals.length === 0) {
      // Without captions or WebAudio, safely hold base speed without guessing silence
      return 1;
    }
    return isTimeInSpeech(timeMs, this.speechIntervals, padMs) ? 0.92 : 0.05;
  }

  private startLoop(): void {
    if (this.rafId !== null) return;
    this.lastTickMs = performance.now();
    const tick = (now: number) => {
      const dtMs = Math.min(120, Math.max(0, now - this.lastTickMs));
      this.lastTickMs = now;

      if (this.video && this.controller.getSettings().enabled) {
        if (!this.video.paused && !this.video.ended) {
          let prob: number | null = null;
          if (this.sourceMode === 'webaudio') {
            prob = this.sampleWebAudioSpeechProb(this.video, dtMs);
          }
          if (prob === null) {
            this.sourceMode = 'timeline_fallback';
            prob = this.sampleTimelineSpeechProb(this.video);
          }

          this.lastSpeechProb = prob;
          const stepOut = this.controller.step({ speechProb: prob, dtMs });
          if (Math.abs(this.video.playbackRate - stepOut.currentRate) > 0.015) {
            this.ensurePitchPreservation(this.video);
            this.video.playbackRate = stepOut.currentRate;
          }
        }

        if (now - this.lastBroadcastMs >= 180) {
          this.lastBroadcastMs = now;
          this.onStateChange?.(this.getState());
        }
      }

      this.rafId = window.requestAnimationFrame(tick);
    };

    this.rafId = window.requestAnimationFrame(tick);
  }

  private stopLoop(): void {
    if (this.rafId !== null) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
  }
}
