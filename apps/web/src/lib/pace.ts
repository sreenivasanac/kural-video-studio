import type { Job, Video } from "@lucid/shared-types";

/* The Phase 2 shapes from the plan. Replace them with the generated types once the API has them. */
export type Pacing = {
  pause_threshold_sec: number;
  kept_breath_sec: number;
  speech_speed: number;
  silence_speed: number;
  keep_music: boolean;
  chapter_start_sec: number | null;
  chapter_end_sec: number | null;
};
export type SilenceMap = {
  source: "vad" | "transcript";
  music_analyzed: boolean;
  pauses: [number, number][];
  protected: [number, number][];
};
export type RenderKind = "pace_map" | "pace_mp4" | "car_m4a";
export type RenderJob = Omit<Job, "kind"> & { kind: RenderKind; eta_sec: number | null };
export type Rendered = { id: string; size_bytes: number; duration_ms: number; mime_type: string; pinned: boolean };
export type PaceFields = {
  silence_map: SilenceMap | null;
  effective_pacing: Pacing;
  overrides: Partial<Pacing> & { focus?: string };
  /** Where the settings under this video come from, in words: "your Vedanta talks preset". */
  based_on: string;
  render_jobs: RenderJob[];
  paced_mp4: Rendered | null;
  car_m4a: Rendered | null;
};
export type PacedVideo = Video & PaceFields;
export const hasPace = (video: Video): video is PacedVideo => "effective_pacing" in video;

export type Preset = { id: string; label: string; pacing: Partial<Pacing> };
export const PRESETS: Preset[] = [
  { id: "quick", label: "Quick Summary", pacing: { speech_speed: 1.5, pause_threshold_sec: 0.2, kept_breath_sec: 0.1, silence_speed: 3.5, keep_music: false } },
  { id: "vedanta", label: "Vedanta / Tamil Discourse", pacing: { speech_speed: 1.15, pause_threshold_sec: 0.45, kept_breath_sec: 0.25, silence_speed: 2, keep_music: true } },
  { id: "fast", label: "Natural Fast 1.35x", pacing: { speech_speed: 1.35, pause_threshold_sec: 0.3, kept_breath_sec: 0.15, silence_speed: 2.5, keep_music: true } },
  { id: "car", label: "Car Audio", pacing: { speech_speed: 1.2, pause_threshold_sec: 0.35, kept_breath_sec: 0.2, silence_speed: 2.5, keep_music: true } },
];
export const presetOf = (pacing: Pacing) =>
  PRESETS.find(({ pacing: p }) => Object.entries(p).every(([key, value]) => pacing[key as keyof Pacing] === value))?.id ?? null;

/** What the player on the page can really do.
 *  file: full pacing. youtube: its own speeds, and jumps over long pauses. post: nothing. */
export type Surface = "file" | "youtube" | "post";
export const LONG_PAUSE_MS = 1500;
export const longPauses = (map: SilenceMap) => map.pauses.filter(([from, to]) => to - from >= LONG_PAUSE_MS);

/** How long the talk takes to play with these settings, in seconds. An estimate until it is rendered. */
export function pacedLength(durationSec: number, map: SilenceMap | null, pacing: Pacing, surface: Surface = "file") {
  const from = (pacing.chapter_start_sec ?? 0) * 1000;
  const until = (pacing.chapter_end_sec ?? durationSec) * 1000;
  const floor = surface === "youtube" ? LONG_PAUSE_MS : pacing.pause_threshold_sec * 1000;
  let cut = 0;
  for (const [start, end] of map?.pauses ?? []) {
    if (start < from || end > until || end - start < floor) continue;
    if (pacing.keep_music && map!.protected.some(([a, b]) => start < b && end > a)) continue;
    cut += end - start - pacing.kept_breath_sec * 1000;
  }
  return (until - from - cut) / 1000 / pacing.speech_speed;
}

export function size(bytes: number) {
  return bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.round(bytes / 1e6)} MB`;
}
/** 80 → "About 1 min 20 s left" */
export function timeLeft(sec: number | null) {
  if (sec === null) return "Working out how long this takes";
  if (sec < 60) return `About ${Math.max(5, Math.round(sec / 5) * 5)} s left`;
  if (sec < 3600) return `About ${Math.floor(sec / 60)} min${sec < 600 && sec % 60 >= 10 ? ` ${Math.floor((sec % 60) / 10) * 10} s` : ""} left`;
  return `About ${Math.floor(sec / 3600)} h ${Math.floor((sec % 3600) / 60)} min left`;
}
export const seconds = (value: number) => `${value.toFixed(2)} s`;
export const times = (value: number) => `${Number(value.toFixed(2))}x`;
