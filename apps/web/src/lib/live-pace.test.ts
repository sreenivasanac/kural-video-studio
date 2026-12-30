import type { Pacing, SilenceMap } from "@lucid/shared-types";
import fc from "fast-check";
import { expect, test } from "vitest";
import { driveFile, livePlan, longPauses, paceAt } from "./live-pace";
import { isStale, playedLength, presetOf, PRESETS, renderedLength, size, timeLeft } from "./pace";

const PACING: Pacing = {
  speech_speed: 1.5, pause_threshold_sec: 0.3, kept_breath_sec: 0.2, silence_speed: 3, keep_music: true, chapter_start_sec: null, chapter_end_sec: null,
};
/** 100 s: a short pause, a 1 s pause, a 4 s pause, and music from 60 to 70 s with a pause inside it. */
const MAP: SilenceMap = {
  source: "vad", music_analyzed: true, min_pause_sec: 0.15,
  pauses: [[5_000, 5_200], [10_000, 11_000], [20_000, 24_000], [63_000, 66_000]],
  protected: [[60_000, 70_000]],
};

test("a file speeds through a pause, jumps a long one, and leaves music alone", () => {
  const plan = livePlan(MAP, PACING, "file");
  expect(paceAt(plan, 2)).toEqual({ rate: 1.5 });
  expect(paceAt(plan, 5.1)).toEqual({ rate: 1.5 }); // shorter than the threshold
  expect(paceAt(plan, 10.05)).toEqual({ rate: 1.5 }); // half of the breath that stays
  expect(paceAt(plan, 10.5)).toEqual({ rate: 3 });
  expect(paceAt(plan, 22)).toEqual({ rate: 1.5, jump: 23.9 });
  expect(paceAt(plan, 23.9)).toEqual({ rate: 1.5 }); // landed: jumping again would never end
  expect(paceAt(plan, 64)).toEqual({ rate: 1 });
  expect(paceAt(livePlan(MAP, { ...PACING, keep_music: false }, "file"), 64)).toEqual({ rate: 1.5, jump: 65.9 });
});

test("YouTube only gets a speed it offers, and only jumps long pauses", () => {
  const plan = livePlan(MAP, { ...PACING, speech_speed: 1.35 }, "youtube", [0.5, 1, 1.25, 1.5, 2]);
  expect(paceAt(plan, 2)).toEqual({ rate: 1.25 });
  expect(paceAt(plan, 10.5)).toEqual({ rate: 1.25 });
  expect(paceAt(plan, 22)).toEqual({ rate: 1.25, jump: 23.9 });
  expect(paceAt(plan, 64)).toEqual({ rate: 1 });
  expect(paceAt(livePlan(MAP, PACING, "youtube", [1]), 2)).toEqual({ rate: 1 });
  expect(longPauses(MAP)).toHaveLength(2);
});

/** Plays 100 s of the talk against a clock, one tick at a time, and notes the speed at each moment. */
function play(from: number, until: number, held = false) {
  const plan = livePlan(MAP, PACING, "file");
  const media = { currentTime: from, playbackRate: 1 };
  const heard: [number, number][] = [];
  let clock = 0;
  while (media.currentTime < until) {
    driveFile(media, plan, held);
    heard.push([media.currentTime, media.playbackRate]);
    media.currentTime += media.playbackRate * 0.06;
    clock += 0.06;
  }
  return { heard, clock };
}

test("the speed rises over a few ticks and is back before the words start", () => {
  const { heard } = play(9, 12);
  const rates = heard.map(([, rate]) => rate);
  expect(Math.max(...rates)).toBe(3);
  rates.forEach((rate, i) => i && expect(rate - rates[i - 1]!).toBeLessThanOrEqual(0.75));
  for (const [at, rate] of heard) if (at >= 11 || (at < 10 && at > 9.2)) expect(rate).toBe(1.5);
});

test("the last word before a pause is heard to its end, however fast the talk plays", () => {
  const plan = livePlan({ ...MAP, pauses: [[10_000, 14_000]] }, { ...PACING, speech_speed: 2, kept_breath_sec: 0.08 }, "file");
  const media = { currentTime: 9.93, playbackRate: 2 }; // one tick ahead is already inside the cut, from 10.04
  driveFile(media, plan, false);
  expect(media).toEqual({ currentTime: 9.93, playbackRate: 2 });
  media.currentTime = 10.05;
  driveFile(media, plan, false);
  expect(media).toEqual({ currentTime: 13.96, playbackRate: 2 });
});

test("a pause that runs into music stays whole", () => {
  const plan = livePlan({ ...MAP, pauses: [[56_000, 61_000]] }, PACING, "file");
  expect(paceAt(plan, 58)).toEqual({ rate: 1.5 });
});

test("just after a person moves the player it stays there, at the speaking speed", () => {
  for (const [from, until] of [[21, 21.5], [10.2, 10.6]] as const) {
    expect(play(from, until, true).heard.every(([, rate]) => rate === 1.5)).toBe(true);
  }
  expect(play(21, 23.95).heard[0]).toEqual([23.9, 1.5]);
});

test("the length shown is the time it takes", () => {
  // 90 s of speech less two cuts of 0.8 and 3.8 s, at 1.5x, and 10 s of music at 1x.
  expect(renderedLength(100, MAP, PACING)).toBeCloseTo((90 - 0.8 - 3.8) / 1.5 + 10, 9);
  // Playing here, the 0.8 s runs at 3x and the long pause is jumped.
  expect(playedLength(100, MAP, PACING, "file")).toBeCloseTo((90 - 0.8 - 3.8) / 1.5 + 0.8 / 3 + 10, 9);
  expect(playedLength(100, MAP, PACING, "youtube", [1, 1.5])).toBeCloseTo((90 - 3.8) / 1.5 + 10, 9);
  expect(Math.abs(play(0, 100).clock - playedLength(100, MAP, PACING, "file"))).toBeLessThan(0.6);
  // Only part of the talk: 8 to 22 s, which ends inside the long pause.
  expect(renderedLength(100, MAP, { ...PACING, chapter_start_sec: 8, chapter_end_sec: 22 })).toBeCloseTo((14 - 0.8 - 1.9) / 1.5, 9);
  expect(renderedLength(100, null, PACING)).toBeCloseTo(100 / 1.5, 9);
});

test("no map can make a talk longer, or shorter than its own speed allows", () => {
  const maps = fc.array(fc.tuple(fc.integer({ min: 1, max: 5000 }), fc.integer({ min: 150, max: 6000 })), { maxLength: 40 }).map((parts) => {
    let at = 0;
    const pauses = parts.map(([gap, length]): [number, number] => [(at += gap), (at += length)]);
    return { map: { ...MAP, pauses, protected: [] }, sec: at / 1000 + 1, silent: parts.reduce((sum, [, length]) => sum + length, 0) / 1000 };
  });
  fc.assert(fc.property(maps, fc.constantFrom(...PRESETS), ({ map, sec, silent }, { pacing }) => {
    const all = { ...PACING, ...pacing };
    const file = renderedLength(sec, map, all);
    expect(file).toBeLessThanOrEqual(sec / all.speech_speed + 1e-6);
    expect(file).toBeGreaterThanOrEqual((sec - silent) / all.speech_speed - 1e-6);
    expect(playedLength(sec, map, all, "file")).toBeGreaterThanOrEqual(file - 1e-6);
  }));
});

test("a preset is recognised, and a file made with other settings is out of date", () => {
  expect(presetOf({ ...PACING, ...PRESETS[1]!.pacing })).toBe("vedanta");
  expect(presetOf(PACING)).toBeNull();
  expect(isStale(PACING, { ...PACING, speech_speed: 1.4 })).toBe(true);
  expect(isStale(PACING, { ...PACING, silence_speed: 4 })).toBe(false); // files cut pauses
  expect(isStale({ ...PACING, chapter_end_sec: undefined }, PACING)).toBe(false);
});

test("time left reads like a person would say it", () => {
  expect(timeLeft(82)).toBe("About 1 min 20 s left");
  expect(timeLeft(7920)).toBe("About 2 h 12 min left");
  expect(timeLeft(null)).toBe("Working out how long this takes");
});

test("a size reads the way the limits are set: 4 GB is 4 GB, and a small file isn't nothing", () => {
  const MB = 1024 ** 2;
  expect(size(4 * 1024 * MB)).toBe("4 GB");
  expect(size(1.5 * 1024 * MB)).toBe("1.5 GB");
  expect(size(13.4 * MB)).toBe("13 MB");
  expect(size(0.3 * MB)).toBe("0.3 MB");
  expect(size(1)).toBe("0.1 MB");
  expect(size(0)).toBe("0 MB");
});
