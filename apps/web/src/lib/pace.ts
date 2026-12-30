import type { Overrides, Pacing, SilenceMap } from "@lucid/shared-types";
import { cuts, lengthOf, livePlan, type Surface } from "./live-pace";

export type RenderKind = "pace_mp4" | "car_m4a";

/** One tap each. Applying one saves these numbers for the video. */
export const PRESETS: { id: string; label: string; pacing: Partial<Pacing> }[] = [
  { id: "quick", label: "Quick Summary", pacing: { speech_speed: 1.5, pause_threshold_sec: 0.2, kept_breath_sec: 0.1, silence_speed: 3.5, keep_music: false } },
  { id: "vedanta", label: "Vedanta / Tamil Discourse", pacing: { speech_speed: 1.15, pause_threshold_sec: 0.45, kept_breath_sec: 0.25, silence_speed: 2, keep_music: true } },
  { id: "fast", label: "Natural Fast 1.35x", pacing: { speech_speed: 1.35, pause_threshold_sec: 0.3, kept_breath_sec: 0.15, silence_speed: 2.5, keep_music: true } },
  { id: "car", label: "Car Audio", pacing: { speech_speed: 1.2, pause_threshold_sec: 0.35, kept_breath_sec: 0.2, silence_speed: 2.5, keep_music: true } },
];
export const presetOf = (pacing: Pacing) =>
  PRESETS.find(({ pacing: p }) => Object.entries(p).every(([key, value]) => pacing[key as keyof Pacing] === value))?.id ?? null;

/** How long the rendered file will be, in seconds. An estimate: the file ends on a step of 1/30 s. */
export function renderedLength(durationSec: number, map: SilenceMap | null, pacing: Pacing) {
  const plan = {
    speech: pacing.speech_speed, pause: 1, jumpFrom: 0, cuts: cuts(map, pacing),
    music: map && pacing.keep_music ? map.protected.map(([a, b]): [number, number] => [a / 1000, b / 1000]) : [],
  };
  return lengthOf(plan, pacing.chapter_start_sec ?? 0, pacing.chapter_end_sec ?? durationSec);
}

/** How long the whole talk takes to play here with Natural Pace on, in seconds. */
export const playedLength = (durationSec: number, map: SilenceMap, pacing: Pacing, surface: Surface, rates?: number[]) =>
  lengthOf(livePlan(map, pacing, surface, rates), 0, durationSec);

/** Whether anything was changed for one video only. */
export const isChanged = (overrides: Overrides) => Object.values(overrides).some((value) => value !== null && value !== "");

/** Whether a file was made with other settings than the ones in force. The speed through pauses only matters
 *  while playing here: a file cuts them. */
export function isStale(made: Pacing, now: Pacing) {
  const keys = ["speech_speed", "pause_threshold_sec", "kept_breath_sec", "keep_music", "chapter_start_sec", "chapter_end_sec"] as const;
  return keys.some((key) => (made[key] ?? null) !== (now[key] ?? null));
}

/** Counts in 1024s, as the server's limits do, so a 4 GB limit reads "4 GB". */
export function size(bytes: number) {
  const mb = bytes / 1024 ** 2;
  if (mb >= 1024) return `${Number((mb / 1024).toFixed(1))} GB`;
  return `${mb >= 1 || !bytes ? Math.round(mb) : Math.max(0.1, Number(mb.toFixed(1)))} MB`;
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
