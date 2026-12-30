import { useMemo, useSyncExternalStore } from "react";
import { useModels } from "./models";

/** Parts of Lucid a person can hide on one device. `label` is what Settings calls them. */
export const MODULES = [
  { key: "car", label: "Car Listen" },
  { key: "pace", label: "Natural Pace" },
  { key: "files", label: "Faster video and car audio files" },
] as const;
export type Shown = Record<(typeof MODULES)[number]["key"], boolean>;

const KEY = "lucid-modules";
const CHANGED = "lucid:modules";
let blocked: string | null = null; // storage is off: the choice lasts until the page closes

/** This device's own choice, then the account's starting choice, then everything. */
export function shown(saved: string | null, defaults: Record<string, boolean> = {}): Shown {
  let own: Record<string, unknown> = {};
  try {
    own = JSON.parse(saved ?? "{}") ?? {};
  } catch {
    // Not something Lucid wrote. Start again from the defaults.
  }
  const pick = (key: string) => (typeof own[key] === "boolean" ? (own[key] as boolean) : (defaults[key] ?? true));
  return { car: pick("car"), pace: pick("pace"), files: pick("files") };
}

const read = () => {
  try {
    return localStorage.getItem(KEY) ?? blocked;
  } catch {
    return blocked;
  }
};

export function setModules(next: Shown) {
  blocked = JSON.stringify(next);
  try {
    localStorage.setItem(KEY, blocked);
  } catch {
    // Kept in `blocked`.
  }
  window.dispatchEvent(new Event(CHANGED));
}

export function useModules(): Shown {
  const defaults = useModels().settings?.modules;
  const saved = useSyncExternalStore((changed) => {
    window.addEventListener(CHANGED, changed);
    return () => window.removeEventListener(CHANGED, changed);
  }, read);
  return useMemo(() => shown(saved, defaults), [saved, defaults]);
}
