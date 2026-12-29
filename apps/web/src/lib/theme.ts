import { useSyncExternalStore } from "react";

export type Theme = "dark" | "light";
const KEY = "lucid-theme"; // also read by /theme.js
const CHANGED = "lucid:theme";

export function setTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  document.querySelector<HTMLMetaElement>('meta[name="theme-color"]')!.content = theme === "light" ? "#f3f6fa" : "#090d16";
  try {
    localStorage.setItem(KEY, theme);
  } catch {
    // Storage is blocked: the choice lasts until the page closes.
  }
  window.dispatchEvent(new Event(CHANGED));
}

export function useTheme(): Theme {
  return useSyncExternalStore(
    (changed) => {
      window.addEventListener(CHANGED, changed);
      return () => window.removeEventListener(CHANGED, changed);
    },
    () => (document.documentElement.dataset.theme === "light" ? "light" : "dark"),
  );
}
