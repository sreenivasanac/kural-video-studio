import type { TimeMap } from "@lucid/shared-types";
import fc from "fast-check";
import { expect, test } from "vitest";
import { covers, toOutput, toSource } from "./time-map";

// 10 to 20 s at 2x, a cut to 23 s, then music at its own speed to 27 s.
const MAP: TimeMap = {
  source_duration_ms: 60_000, output_duration_ms: 9000,
  segments: [
    { src_start_ms: 10_000, src_end_ms: 20_000, out_start_ms: 0, out_end_ms: 5000, rate: 2 },
    { src_start_ms: 23_000, src_end_ms: 27_000, out_start_ms: 5000, out_end_ms: 9000, rate: 1 },
  ],
};

test("a moment of the talk is found in the file, and back", () => {
  expect(toOutput(MAP, 14)).toBe(2);
  expect(toOutput(MAP, 24)).toBe(6);
  expect(toSource(MAP, 2)).toBe(14);
  expect(toSource(MAP, 6)).toBe(24);
});

test("a cut moment plays from the cut, and moments outside the part from its ends", () => {
  expect(toOutput(MAP, 21.5)).toBe(5);
  expect(toOutput(MAP, 3)).toBe(0);
  expect(toOutput(MAP, 50)).toBe(9);
  expect([3, 10, 21.5, 27, 28].map((sec) => covers(MAP, sec))).toEqual([false, true, true, true, false]);
});

const maps = fc
  .array(fc.record({ gap: fc.integer({ min: 0, max: 4000 }), length: fc.integer({ min: 100, max: 90_000 }), rate: fc.double({ min: 1, max: 2, noNaN: true }) }), { minLength: 1, maxLength: 30 })
  .map((parts) => {
    let src = 0;
    let out = 0;
    const segments = parts.map(({ gap, length, rate }) => {
      const row = { src_start_ms: src + gap, src_end_ms: src + gap + length, out_start_ms: out, out_end_ms: out + length / rate, rate };
      src = row.src_end_ms;
      out = row.out_end_ms;
      return row;
    });
    return { source_duration_ms: src, output_duration_ms: out, segments } satisfies TimeMap;
  });

test("there and back is the same place, and later in the talk is never earlier in the file", () => {
  fc.assert(fc.property(maps, fc.double({ min: 0, max: 1, noNaN: true }), fc.double({ min: 0, max: 1, noNaN: true }), (map, a, b) => {
    const end = map.output_duration_ms / 1000;
    expect(toOutput(map, toSource(map, a * end))).toBeCloseTo(a * end, 5);
    const [first, second] = [Math.min(a, b), Math.max(a, b)].map((x) => (x * map.source_duration_ms) / 1000);
    expect(toOutput(map, first!)).toBeLessThanOrEqual(toOutput(map, second!) + 1e-9);
  }));
});
