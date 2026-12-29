import type { Ask, Comments, Insights, Lang, Script, Segment, Style, Summary } from "@lucid/shared-types";
import type { ReactNode } from "react";

export const TABS = ["insights", "summary", "comments", "transcript"] as const;
export type Tab = (typeof TABS)[number];
export type Format = "list" | "prose" | "qa";
export type Depth = "detailed" | "concise";

/** What the reader is looking at. The page keeps it in the URL. */
export type View = {
  tab: Tab;
  style: Style;
  format: Format;
  depth: Depth;
  script: Script;
  find: string;
};

export const DEFAULT_VIEW: View = {
  tab: "insights",
  style: "insightful",
  format: "list",
  depth: "detailed",
  script: "codemix",
  find: "",
};

/** One tab's content: ready, on its way, or not available with a way forward. */
export type Loadable<T> =
  | { state: "ready"; data: T }
  | { state: "loading"; label?: string }
  | { state: "message"; message: string; action?: ReactNode };

export type TranscriptView = { segments: Segment[]; lines: string[]; note?: string };

export type CompanionProps = {
  view: View;
  onView: (change: Partial<View>) => void;
  nativeLang: Lang | null;
  insights: Loadable<Insights>;
  summary: Loadable<Summary>;
  comments: Loadable<Comments>;
  transcript: Loadable<TranscriptView>;
  /** Null when this player can't be moved, which turns timestamps into plain text. */
  onSeek: ((sec: number) => void) | null;
  currentSec: number;
  /** What the share button passes on. */
  share: { title: string; url: string };
  notify: (message: string) => void;
  /** Contents of the tune popover. */
  tune: (close: () => void) => ReactNode;
  ask?: (question: string) => Promise<Ask>;
};
