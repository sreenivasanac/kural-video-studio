import type { Pacing, SilenceMap } from "@lucid/shared-types";

/* Natural Pace while a video plays here: which moments to jump over, and how fast to play the rest.
   A player on this page can do all of it. YouTube's only takes its own speeds and jumps, so there only
   long pauses go. */
export type Surface = "file" | "youtube";
export type Span = [number, number];
/** Seconds of the talk. */
export type LivePlan = { speech: number; pause: number; cuts: Span[]; music: Span[]; jumpFrom: number };

const LONG_PAUSE_SEC = 1.5;
/** After a person moves the player, leave it alone this long, so it stays where they put it. */
export const HOLD_MS = 500;
export const TICK_MS = { file: 60, youtube: 250 };
/** YouTube's usual speeds, for lengths shown before its player has said which it takes. */
const YOUTUBE_RATES = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2];
const FRAME = 1 / 30;
/** The fastest a file speeds up from one tick to the next, so a pause fades in instead of snapping. */
const RAMP = 0.75;

export const nearest = (rates: number[], wanted: number) =>
  rates.reduce((best, rate) => (Math.abs(rate - wanted) < Math.abs(best - wanted) ? rate : best), rates[0] ?? 1);
const spans = (pairs: [number, number][]): Span[] => pairs.map(([from, to]) => [from / 1000, to / 1000]);

export const longPauses = (map: SilenceMap) => map.pauses.filter(([from, to]) => to - from >= LONG_PAUSE_SEC * 1000);

/** The middle of each pause of at least `floor` seconds, with half a breath left on both sides.
 *  The same rule as `cuts` in backend/lucid_pacing/planner.py. */
export function cuts(map: SilenceMap | null, pacing: Pacing, floor = pacing.pause_threshold_sec): Span[] {
  if (!map) return [];
  const kept = pacing.kept_breath_sec;
  const music = pacing.keep_music ? spans(map.protected) : [];
  return spans(map.pauses)
    .filter(([from, to]) => to - from >= floor && to - from >= kept + FRAME && !music.some(([a, b]) => from < b && to > a))
    .map(([from, to]) => [from + kept / 2, to - kept / 2]);
}

export function livePlan(map: SilenceMap, pacing: Pacing, surface: Surface, rates = YOUTUBE_RATES): LivePlan {
  const youtube = surface === "youtube";
  return {
    speech: youtube ? nearest(rates, pacing.speech_speed) : pacing.speech_speed,
    pause: pacing.silence_speed,
    cuts: cuts(map, pacing, youtube ? LONG_PAUSE_SEC : undefined),
    music: pacing.keep_music ? spans(map.protected) : [],
    jumpFrom: youtube ? 0 : LONG_PAUSE_SEC,
  };
}

/** The stretch this moment is in. They are in order and don't overlap, and a long talk has thousands. */
function around(list: Span[], sec: number) {
  let low = 0;
  let high = list.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (list[middle]![1] <= sec) low = middle + 1;
    else high = middle;
  }
  const found = list[low];
  return found && found[0] <= sec ? found : undefined;
}

/** What the player should do at this moment. */
export function paceAt(plan: LivePlan, sec: number): { rate: number; jump?: number } {
  if (around(plan.music, sec)) return { rate: 1 };
  const cut = around(plan.cuts, sec);
  if (!cut) return { rate: plan.speech };
  return cut[1] - cut[0] > plan.jumpFrom ? { rate: plan.speech, jump: cut[1] } : { rate: plan.pause };
}

/** Slow down at once, so the first word after a pause is never rushed. Speed up over a few ticks. */
const ramp = (now: number, wanted: number) => Math.min(wanted, now + RAMP);

/** Drives a file's player. Call it every tick while playing; `held` is true just after a person moved it. */
export function driveFile(media: Pick<HTMLMediaElement, "currentTime" | "playbackRate">, plan: LivePlan, held: boolean) {
  // Look one tick ahead, but only to slow down: the pause has to be over before the words start, not one
  // tick after. Speeding up or jumping early would cut into the last word before it.
  const ahead = media.currentTime + (media.playbackRate * TICK_MS.file) / 1000;
  if (held) {
    media.playbackRate = paceAt({ ...plan, cuts: [] }, ahead).rate;
    return;
  }
  const here = paceAt(plan, media.currentTime);
  if (here.jump !== undefined) {
    media.currentTime = here.jump;
    media.playbackRate = here.rate;
  } else media.playbackRate = ramp(media.playbackRate, Math.min(here.rate, paceAt(plan, ahead).rate));
}

/** How long the talk takes with this plan, between two moments of it. */
export function lengthOf(plan: LivePlan, from: number, until: number) {
  const edges = [from, until, ...[...plan.cuts, ...plan.music].flat().filter((at) => at > from && at < until)].sort((a, b) => a - b);
  let total = 0;
  for (let i = 1; i < edges.length; i++) {
    const { rate, jump } = paceAt(plan, (edges[i - 1]! + edges[i]!) / 2);
    if (jump === undefined) total += (edges[i]! - edges[i - 1]!) / rate;
  }
  return total;
}
