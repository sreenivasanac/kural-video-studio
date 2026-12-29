import { DEFAULT_VIEW, TABS, type View } from "@lucid/companion-ui";
import { act, renderHook } from "@testing-library/react";
import fc from "fast-check";
import { createElement, type ReactNode } from "react";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { expect, test } from "vitest";
import { readView, useView, writeView } from "./view";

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

test("Back undoes a tab or a filter, not each letter typed", () => {
  const wrapper = ({ children }: { children: ReactNode }) => createElement(MemoryRouter, null, children);
  const { result } = renderHook(() => ({ view: useView(), go: useNavigate() }), { wrapper });
  const change = (patch: Partial<View>) => act(() => result.current.view[1](patch));
  change({ tab: "transcript" });
  change({ find: "a" });
  change({ find: "ab" });
  change({ tab: "transcript" }); // already there
  change({ script: "translit" });
  act(() => result.current.go(-1));
  expect(result.current.view[0]).toMatchObject({ tab: "transcript", script: "codemix", find: "ab" });
  act(() => result.current.go(-1));
  expect(result.current.view[0]).toEqual(DEFAULT_VIEW);
});
