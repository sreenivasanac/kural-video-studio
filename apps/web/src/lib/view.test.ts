import { DEFAULT_VIEW, TABS, type View } from "@lucid/companion-ui";
import fc from "fast-check";
import { expect, test } from "vitest";
import { readView, writeView } from "./view";

const views = fc.record<View>({
  tab: fc.constantFrom(...TABS),
  style: fc.constantFrom("insightful", "actionable", "study"),
  format: fc.constantFrom("list", "prose", "qa"),
  depth: fc.constantFrom("detailed", "concise"),
  script: fc.constantFrom("codemix", "native", "translit", "english"),
  find: fc.string({ unit: "binary" }),
});

test("any view survives a trip through the address", () => {
  fc.assert(
    fc.property(views, views, (first, second) => {
      const once = writeView(new URLSearchParams(), first);
      const twice = writeView(once, second); // changing the view leaves nothing of the old one
      expect(readView(new URLSearchParams(twice.toString()))).toEqual(second);
    }),
  );
});

test("nonsense in the address falls back to the defaults", () => {
  expect(readView(new URLSearchParams("tab=admin&style=&script=<b>&depth=toString"))).toEqual(DEFAULT_VIEW);
});

test("other parts of the address are kept, and defaults stay out of it", () => {
  const next = writeView(new URLSearchParams("talk=abc&style=study"), { style: "insightful", tab: "insights" });
  expect(next.toString()).toBe("talk=abc&tab=insights");
});
