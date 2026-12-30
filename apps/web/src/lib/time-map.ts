import type { TimeMap } from "@lucid/shared-types";

/* The rendered file is shorter than the talk. These turn a moment of one into the same moment of the other.
   The same sums as `to_output` and `to_source` in backend/lucid_pacing/planner.py. Seconds in, seconds out. */
type Row = TimeMap["segments"][number];

const rowAt = (rows: Row[], ms: number, key: "src_start_ms" | "out_start_ms") =>
  rows.findLast((row) => row[key] <= ms) ?? rows[0]!;
const within = (value: number, low: number, high: number) => Math.min(Math.max(value, low), high);

/** A moment that was cut is where the cut is. */
export function toOutput(map: TimeMap, sec: number) {
  const row = rowAt(map.segments, sec * 1000, "src_start_ms");
  return (row.out_start_ms + (within(sec * 1000, row.src_start_ms, row.src_end_ms) - row.src_start_ms) / row.rate) / 1000;
}

export function toSource(map: TimeMap, sec: number) {
  const row = rowAt(map.segments, sec * 1000, "out_start_ms");
  return (row.src_start_ms + (within(sec * 1000, row.out_start_ms, row.out_end_ms) - row.out_start_ms) * row.rate) / 1000;
}

/** Whether a moment is in the part that was rendered. Not every file holds the whole talk. */
export const covers = (map: TimeMap, sec: number) =>
  map.segments[0]!.src_start_ms <= sec * 1000 && sec * 1000 <= map.segments.at(-1)!.src_end_ms;
