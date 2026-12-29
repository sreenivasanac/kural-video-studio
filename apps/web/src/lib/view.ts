import { DEFAULT_VIEW, TABS, type View } from "@lucid/companion-ui";
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";

const ALLOWED = {
  tab: TABS,
  style: ["insightful", "actionable", "study"],
  format: ["list", "prose", "qa"],
  depth: ["detailed", "concise"],
  script: ["codemix", "native", "translit", "english"],
} as const;

export function readView(params: URLSearchParams): View {
  const pick = <K extends keyof typeof ALLOWED>(key: K) => {
    const value = params.get(key);
    return (ALLOWED[key] as readonly string[]).includes(value ?? "") ? value : DEFAULT_VIEW[key];
  };
  return {
    tab: pick("tab"),
    style: pick("style"),
    format: pick("format"),
    depth: pick("depth"),
    script: pick("script"),
    find: params.get("find") ?? "",
  } as View;
}

export function writeView(params: URLSearchParams, change: Partial<View>): URLSearchParams {
  const next = new URLSearchParams(params);
  for (const [key, value] of Object.entries(change)) {
    // Defaults stay out of the address, except the tab, which people share.
    if (value === "" || (key !== "tab" && value === DEFAULT_VIEW[key as keyof View])) next.delete(key);
    else next.set(key, value);
  }
  return next;
}

/** The companion's tab, filters and search, kept in the address so a reload or a shared link restores them.
 *  Back returns to the previous tab or filter. Typing in the search box is not a step of its own. */
export function useView(): [View, (change: Partial<View>) => void] {
  const [params, setParams] = useSearchParams();
  const view = useMemo(() => readView(params), [params]);
  const change = useCallback(
    (patch: Partial<View>) => {
      const step = Object.entries(patch).some(([key, value]) => key !== "find" && value !== view[key as keyof View]);
      setParams((now) => writeView(now, patch), { replace: !step, preventScrollReset: true });
    },
    [setParams, view],
  );
  return [view, change];
}
