import fc from "fast-check";
import { expect, test } from "vitest";
import { dollars } from "./money";

test.each([
  [0, "$0.00"], [1, "under $0.01"], [9_999, "under $0.01"], [10_000, "$0.01"],
  [250_001, "$0.26"], [260_000, "$0.26"], [15_000_000, "$15.00"],
])("%i micro-USD reads %s", (micro, text) => {
  expect(dollars(micro)).toBe(text);
});

test("an amount never looks smaller than it is, or more than a cent larger", () => {
  fc.assert(
    fc.property(fc.integer({ min: 10_000, max: 1_000_000_000 }), (micro) => {
      const shown = Math.round(Number(dollars(micro).slice(1)) * 1_000_000);
      expect(shown).toBeGreaterThanOrEqual(micro);
      expect(shown - micro).toBeLessThan(10_000);
    }),
  );
});
