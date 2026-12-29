import type { Lang, Span } from "@lucid/shared-types";
import { Fragment, type ReactNode } from "react";

/** 65 → "1:05", 3725 → "1:02:05" */
export function clock(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor(total / 60) % 60;
  const tail = String(total % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${tail}` : `${minutes}:${tail}`;
}

const INDIC = /([\u0B80-\u0BFF\u0900-\u097F]+(?:[\s\u200C\u200D.,;:!?'"’”()-]*[\u0B80-\u0BFF\u0900-\u097F]+)*)/;

export type Run = { text: string; lang?: Lang };

/** Split text wherever the writing system changes, so fonts, line height and screen readers follow it. */
export function runs(text: string, lang: Lang | null): Run[] {
  return text
    .split(INDIC)
    .filter(Boolean)
    .flatMap((part) => {
      if (/[\u0B80-\u0BFF]/.test(part) && /[\u0900-\u097F]/.test(part)) {
        // Tamil right beside Devanagari: separate the two.
        return part
          .split(/([\u0B80-\u0BFF][\u0B80-\u0BFF\s\u200C\u200D]*)/)
          .filter(Boolean)
          .map((piece) => tag(piece, lang));
      }
      return [tag(part, lang)];
    });
}

function tag(text: string, lang: Lang | null): Run {
  if (/[\u0B80-\u0BFF]/.test(text)) return { text, lang: "ta" };
  // Hindi and Sanskrit share Devanagari, so the talk's own language decides.
  if (/[\u0900-\u097F]/.test(text)) return { text, lang: lang === "hi" ? "hi" : "sa" };
  return { text };
}

export function Text({ children, lang, find }: { children: string; lang: Lang | null; find?: string }) {
  return runs(children, lang).map((run, i) =>
    run.lang ? (
      <span key={i} lang={run.lang}>
        <Found text={run.text} find={find} />
      </span>
    ) : (
      <Found key={i} text={run.text} find={find} />
    ),
  );
}

/** Index ranges of every match, ignoring case. */
export function matches(text: string, find: string): [number, number][] {
  const needle = find.trim().toLowerCase();
  const hay = text.toLowerCase();
  // Lowercasing can change the length of a few rare letters. Then the positions would be off.
  if (!needle || hay.length !== text.length) return [];
  const found: [number, number][] = [];
  for (let at = hay.indexOf(needle); at >= 0; at = hay.indexOf(needle, at + needle.length)) {
    found.push([at, at + needle.length]);
  }
  return found;
}

function Found({ text, find }: { text: string; find?: string }) {
  const found = find ? matches(text, find) : [];
  if (!found.length) return text;
  const parts: ReactNode[] = [];
  let last = 0;
  for (const [start, end] of found) {
    parts.push(text.slice(last, start), <mark key={start} className="found">{text.slice(start, end)}</mark>);
    last = end;
  }
  return [...parts, <Fragment key="end">{text.slice(last)}</Fragment>];
}

export function Rich({ spans, lang }: { spans: Span[]; lang: Lang | null }) {
  return spans.map((span, i) => {
    const text = <Text lang={lang}>{span.text}</Text>;
    if (span.kind === "key") return <mark key={i}>{text}</mark>;
    if (span.kind === "quote") return <span key={i} className="q">{text}</span>;
    return <Fragment key={i}>{text}</Fragment>;
  });
}

export const plain = (spans: Span[]) => spans.map((span) => span.text).join("");

/** A timestamp that moves the player, or plain text when the player can't be controlled. */
export function Time({ sec, onSeek }: { sec: number; onSeek: ((sec: number) => void) | null }) {
  if (!onSeek) return <span className="t t-plain">{clock(sec)}</span>;
  return (
    <button type="button" className="t" aria-label={`Play from ${clock(sec)}`} onClick={() => onSeek(sec)}>
      {clock(sec)}
    </button>
  );
}
