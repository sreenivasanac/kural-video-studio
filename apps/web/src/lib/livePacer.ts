import type { PacingConfig, TranscriptSegment } from '@kural/shared-types';

export type CadenceMode = 'SPEECH' | 'BREATH_HOLD' | 'SILENCE_RAMP';
export type LivePacerSource = 'idle' | 'webaudio' | 'timeline_fallback';

export interface LivePacerState {
  mode: CadenceMode;
  currentRate: number;
  targetRate: number;
  source: LivePacerSource;
}

interface SpeechInterval {
  startMs: number;
  endMs: number;
}

interface AttachedAudioGraph {
  ctx: AudioContext;
  source: MediaElementAudioSourceNode;
  analyser: AnalyserNode;
  buffer: Float32Array<ArrayBuffer>;
}

// WeakMap prevents calling createMediaElementSource twice on the same <audio>/<video> element.
const mediaAudioGraphs = new WeakMap<HTMLMediaElement, AttachedAudioGraph>();

const RAMP_UP_MS = 80;
const RAMP_DOWN_MS = 40;

function ensurePitchPreservation(el: HTMLMediaElement): void {
  el.preservesPitch = true;
  const vendor = el as HTMLMediaElement & {
    webkitPreservesPitch?: boolean;
    mozPreservesPitch?: boolean;
  };
  if ('webkitPreservesPitch' in vendor) {
    vendor.webkitPreservesPitch = true;
  }
  if ('mozPreservesPitch' in vendor) {
    vendor.mozPreservesPitch = true;
  }
}

export class CadenceController {
  private pacing: PacingConfig;
  private mode: CadenceMode = 'SPEECH';
  private currentRate: number;
  private targetRate: number;
  private silenceMs = 0;

  constructor(initial: PacingConfig) {
    this.pacing = { ...initial };
    this.currentRate = initial.base_speed;
    this.targetRate = initial.base_speed;
  }

  updatePacing(next: PacingConfig): void {
    this.pacing = { ...next };
    this.targetRate =
      this.mode === 'SILENCE_RAMP'
        ? Math.max(next.base_speed, next.silence_speed)
        : next.base_speed;
  }

  reset(): void {
    this.mode = 'SPEECH';
    this.silenceMs = 0;
    this.currentRate = this.pacing.base_speed;
    this.targetRate = this.pacing.base_speed;
  }

  step(speechProb: number, dtMs: number): LivePacerState & { source: LivePacerSource } {
    const safeDt = Math.max(0, dtMs);
    const isSpeech = speechProb >= this.pacing.vad_threshold;
    const baseSpeed = Math.max(0.75, Math.min(2.0, this.pacing.base_speed));
    const silenceSpeed = Math.max(baseSpeed, Math.min(4.0, this.pacing.silence_speed));

    if (isSpeech) {
      this.silenceMs = 0;
      this.mode = 'SPEECH';
      this.targetRate = baseSpeed;
    } else {
      this.silenceMs += safeDt;
      if (this.silenceMs < this.pacing.pause_floor_ms) {
        this.mode = 'BREATH_HOLD';
        this.targetRate = baseSpeed;
      } else {
        this.mode = 'SILENCE_RAMP';
        this.targetRate = silenceSpeed;
      }
    }

    if (safeDt > 0 && Math.abs(this.targetRate - this.currentRate) > 0.0005) {
      const rampingUp = this.targetRate > this.currentRate;
      const rampDurationMs = rampingUp ? RAMP_UP_MS : RAMP_DOWN_MS;
      const fullSpan = Math.max(0.25, silenceSpeed - baseSpeed);
      const maxDelta = (fullSpan / rampDurationMs) * safeDt;
      const diff = this.targetRate - this.currentRate;
      if (Math.abs(diff) <= maxDelta) {
        this.currentRate = this.targetRate;
      } else {
        this.currentRate += Math.sign(diff) * maxDelta;
      }
    } else if (safeDt === 0) {
      this.currentRate = Math.min(silenceSpeed, Math.max(baseSpeed, this.currentRate));
    }

    this.currentRate = Number(this.currentRate.toFixed(4));
    return {
      mode: this.mode,
      currentRate: this.currentRate,
      targetRate: this.targetRate,
      source: 'idle',
    };
  }
}

function buildSpeechIntervals(segments: TranscriptSegment[]): SpeechInterval[] {
  const raw: SpeechInterval[] = [];
  for (const seg of segments) {
    if (Array.isArray(seg.words_json) && seg.words_json.length > 0) {
      for (const word of seg.words_json) {
        if (word.e > word.s) raw.push({ startMs: word.s, endMs: word.e });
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
    if (curr.startMs <= last.endMs + 60) {
      last.endMs = Math.max(last.endMs, curr.endMs);
    } else {
      merged.push({ ...curr });
    }
  }
  return merged;
}

function isTimeInSpeech(timeMs: number, intervals: SpeechInterval[], breathPadMs: number): boolean {
  if (intervals.length === 0) return true;
  let lo = 0;
  let hi = intervals.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const item = intervals[mid];
    if (timeMs < item.startMs - breathPadMs) {
      hi = mid - 1;
    } else if (timeMs > item.endMs + breathPadMs) {
      lo = mid + 1;
    } else {
      return true;
    }
  }
  return false;
}

/**
 * Live pitch-safe smart pacer for Studio `<audio>` / `<video>` elements.
 * Uses WebAudio RMS/zero-crossing energy with a transcript-timeline fallback when
 * WebAudio is unavailable or silenced.
 */
export class LiveAudioPacer {
  private el: HTMLMediaElement | null = null;
  private controller: CadenceController;
  private pacing: PacingConfig;
  private intervals: SpeechInterval[] = [];
  private rafId: number | null = null;
  private lastTickMs = 0;
  private lastEmitMs = 0;
  private zeroAccumMs = 0;
  private source: LivePacerSource = 'idle';
  private onStateChange?: (state: LivePacerState) => void;
  private handleVisibilityChange = (): void => {
    if (typeof document !== 'undefined' && document.hidden && this.el) {
      this.controller.reset();
      ensurePitchPreservation(this.el);
      this.el.playbackRate = this.pacing.base_speed;
      this.onStateChange?.({
        mode: 'SPEECH',
        currentRate: this.pacing.base_speed,
        targetRate: this.pacing.base_speed,
        source: this.source,
      });
    }
  };

  constructor(initial: PacingConfig, onStateChange?: (state: LivePacerState) => void) {
    this.pacing = { ...initial };
    this.controller = new CadenceController(initial);
    this.onStateChange = onStateChange;
  }

  setSegments(segments: TranscriptSegment[]): void {
    this.intervals = buildSpeechIntervals(segments);
  }

  updatePacing(next: PacingConfig): void {
    this.pacing = { ...next };
    this.controller.updatePacing(next);
    if (this.el && !this.el.paused) {
      ensurePitchPreservation(this.el);
      this.el.playbackRate = next.base_speed;
    }
  }

  attach(el: HTMLMediaElement | null): void {
    if (this.el === el) return;
    this.detach();
    this.el = el;
    if (!el) return;
    ensurePitchPreservation(el);
    this.setupAudioGraph(el);
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', this.handleVisibilityChange);
    }
    this.startLoop();
  }

  resume(): void {
    if (!this.el) return;
    const graph = mediaAudioGraphs.get(this.el);
    if (graph && graph.ctx.state === 'suspended') {
      void graph.ctx.resume().catch(() => {});
    }
  }

  detach(): void {
    this.stopLoop();
    if (typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', this.handleVisibilityChange);
    }
    if (this.el) {
      try {
        ensurePitchPreservation(this.el);
        this.el.playbackRate = 1.0;
      } catch {
        // Ignore detached media errors
      }
    }
    this.el = null;
    this.source = 'idle';
    this.zeroAccumMs = 0;
    this.controller.reset();
    this.onStateChange?.({
      mode: 'SPEECH',
      currentRate: 1.0,
      targetRate: 1.0,
      source: 'idle',
    });
  }

  private setupAudioGraph(el: HTMLMediaElement): void {
    const existing = mediaAudioGraphs.get(el);
    if (existing) {
      if (existing.ctx.state === 'suspended') {
        void existing.ctx.resume().catch(() => {});
      }
      this.source = 'webaudio';
      return;
    }

    const AudioCtxCtor =
      typeof window !== 'undefined'
        ? window.AudioContext ||
          (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
        : undefined;
    if (!AudioCtxCtor) {
      this.source = 'timeline_fallback';
      return;
    }

    try {
      const ctx = new AudioCtxCtor();
      const source = ctx.createMediaElementSource(el);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 1024;
      analyser.smoothingTimeConstant = 0.2;
      source.connect(analyser);
      analyser.connect(ctx.destination);
      const buffer = new Float32Array(new ArrayBuffer(analyser.fftSize * 4));
      mediaAudioGraphs.set(el, { ctx, source, analyser, buffer });
      this.source = 'webaudio';
      this.zeroAccumMs = 0;
      if (ctx.state === 'suspended') {
        void ctx.resume().catch(() => {});
      }
    } catch {
      this.source = 'timeline_fallback';
    }
  }

  private sampleWebAudioProb(el: HTMLMediaElement, dtMs: number): number | null {
    const graph = mediaAudioGraphs.get(el);
    if (!graph) return null;
    if (graph.ctx.state === 'suspended' && !el.paused) {
      void graph.ctx.resume().catch(() => {});
    }
    graph.analyser.getFloatTimeDomainData(graph.buffer);
    let sumSq = 0;
    let zeroCrossings = 0;
    for (let i = 0; i < graph.buffer.length; i += 1) {
      const s = graph.buffer[i];
      sumSq += s * s;
      if (i > 0 && (graph.buffer[i - 1] >= 0) !== (s >= 0)) {
        zeroCrossings += 1;
      }
    }
    const rms = Math.sqrt(sumSq / graph.buffer.length);
    if (!el.paused && !el.muted && el.volume > 0.01) {
      if (rms === 0) {
        this.zeroAccumMs += dtMs;
        if (this.zeroAccumMs >= 1200) {
          this.source = 'timeline_fallback';
          return null;
        }
      } else {
        this.zeroAccumMs = 0;
        if (this.source === 'timeline_fallback') {
          this.source = 'webaudio';
        }
      }
    }
    const energy = Math.min(1, rms / 0.022);
    const zcr = zeroCrossings / graph.buffer.length;
    const zcrBoost = zcr > 0.01 && zcr < 0.35 ? 1 : 0.7;
    return Math.min(1, Math.max(0, energy * zcrBoost));
  }

  private sampleTimelineProb(el: HTMLMediaElement): number {
    if (this.intervals.length === 0) return 1;
    return isTimeInSpeech((el.currentTime || 0) * 1000, this.intervals, this.pacing.breath_pad_ms)
      ? 0.92
      : 0.05;
  }

  private startLoop(): void {
    if (this.rafId !== null || typeof window === 'undefined') return;
    this.lastTickMs = performance.now();
    const tick = (now: number) => {
      const dtMs = Math.min(120, Math.max(0, now - this.lastTickMs));
      this.lastTickMs = now;
      if (this.el && !this.el.paused && !this.el.ended) {
        if (typeof document !== 'undefined' && document.hidden) {
          this.rafId = window.requestAnimationFrame(tick);
          return;
        }
        let prob: number | null = null;
        // Keep probing an existing WebAudio graph during fallback so genuine digital silence can recover.
        if (this.source === 'webaudio' || mediaAudioGraphs.has(this.el)) {
          prob = this.sampleWebAudioProb(this.el, dtMs);
        }
        if (prob === null) {
          this.source = 'timeline_fallback';
          prob = this.sampleTimelineProb(this.el);
        }
        const snap = this.controller.step(prob, dtMs);
        if (Math.abs(this.el.playbackRate - snap.currentRate) > 0.015) {
          ensurePitchPreservation(this.el);
          this.el.playbackRate = snap.currentRate;
        }
        if (now - this.lastEmitMs >= 140) {
          this.lastEmitMs = now;
          this.onStateChange?.({
            mode: snap.mode,
            currentRate: snap.currentRate,
            targetRate: snap.targetRate,
            source: this.source,
          });
        }
      }
      this.rafId = window.requestAnimationFrame(tick);
    };
    this.rafId = window.requestAnimationFrame(tick);
  }

  private stopLoop(): void {
    if (this.rafId !== null && typeof window !== 'undefined') {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
  }
}
