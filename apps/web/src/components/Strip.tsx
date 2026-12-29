import { clock } from "@lucid/companion-ui";
import type { Chapter, Waveform } from "@lucid/shared-types";
import { useRef, useState, type KeyboardEvent, type MouseEvent } from "react";

const STEP = 10;
const PAGE = 60;

/** The scrubber: how much is said when, where you are, and the chapters under it.
 *  Without the talk's real audio there are no bars to show, and it is a plain line. */
export function Strip({ waveform, chapters, duration, currentSec, onSeek, showChapters = true, skipping = false }: {
  waveform: Waveform | null;
  chapters: Chapter[];
  duration: number;
  currentSec: number;
  onSeek: ((sec: number) => void) | null;
  showChapters?: boolean;
  /** Natural Pace is on, so the player jumps over the long pauses. */
  skipping?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  if (duration <= 0) return null;

  const bars = waveform?.bars ?? [];
  const step = 1000 / bars.length;
  const at = Math.min(1, Math.max(0, currentSec / duration));
  const chapterAt = (sec: number) => chapters.findLast((chapter) => chapter.start <= sec + 0.5) ?? chapters[0];
  const secAt = (event: MouseEvent) => {
    const rect = box.current!.getBoundingClientRect();
    return Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)) * duration;
  };
  const go = (sec: number) => onSeek?.(Math.min(duration - 1, Math.max(0, sec)));

  function onKey(event: KeyboardEvent) {
    const moves: Record<string, number> = {
      ArrowRight: currentSec + STEP, ArrowUp: currentSec + STEP,
      ArrowLeft: currentSec - STEP, ArrowDown: currentSec - STEP,
      PageUp: currentSec + PAGE, PageDown: currentSec - PAGE, Home: 0, End: duration,
    };
    if (event.key in moves) {
      event.preventDefault();
      go(moves[event.key]!);
    }
  }

  const here = chapterAt(currentSec);
  const slider = onSeek
    ? {
        role: "slider", tabIndex: 0, "aria-label": "Position in the talk", "aria-valuemin": 0,
        "aria-valuemax": Math.round(duration), "aria-valuenow": Math.round(currentSec),
        "aria-valuetext": here ? `${clock(currentSec)}, ${here.title}` : clock(currentSec),
        onKeyDown: onKey, onClick: (event: MouseEvent) => go(secAt(event)),
      }
    : {};
  const hovered = hover === null ? undefined : chapterAt(hover);
  return (
    <div className="strip">
      <div className="strip-top">
        <span className="key">
          {bars.length > 0 && <span><i /> Speech</span>}
          {bars.some((bar) => bar.pause) && <span><i className="p" /> {skipping ? "Long pause, skipped" : "Long pause"}</span>}
        </span>
        <span className="num">{clock(currentSec)} / {clock(duration)}</span>
      </div>
      <div
        ref={box}
        className={`wave ${waveform ? "" : "wave-line"} ${onSeek ? "" : "wave-still"}`}
        onPointerMove={(event) => setHover(secAt(event))}
        onPointerLeave={() => setHover(null)}
        {...slider}
      >
        {!waveform && <i className="line"><i style={{ transform: `scaleX(${at})` }} /></i>}
        <svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden>
          {bars.map((bar, i) => {
            const height = bar.pause ? 14 : 14 + (bar.level / 9) * 86;
            const done = (i + 0.5) / bars.length < at;
            return (
              <rect
                key={i}
                className={`${bar.pause ? "pause" : ""} ${done ? "done" : ""}`}
                x={i * step + step * 0.19}
                y={(100 - height) / 2}
                width={step * 0.62}
                height={height}
              />
            );
          })}
        </svg>
        {chapters.slice(1).map((chapter) => (
          <i key={chapter.start} className="tick" style={{ left: `${(chapter.start / duration) * 100}%` }} />
        ))}
        <i className="head" style={{ left: `${at * 100}%` }} />
        {hover !== null && (
          <span className="wave-tip num" style={{ left: `clamp(64px, ${(hover / duration) * 100}%, calc(100% - 64px))` }}>
            {clock(hover)} {hovered?.title}
          </span>
        )}
      </div>
      {showChapters && onSeek && chapters.length > 1 && (
        <div className="chaps" role="group" aria-label="Chapters">
          {chapters.map((chapter, i) => (
            <button
              key={chapter.start}
              type="button"
              title={`${clock(chapter.start)} ${chapter.title}`}
              aria-current={chapter === here ? "true" : undefined}
              style={{ flex: `${Math.max(1, (chapters[i + 1]?.start ?? duration) - chapter.start)} 1 0` }}
              onClick={() => onSeek(chapter.start)}
            >
              <span className="num">{clock(chapter.start)}</span>
              {chapter.title}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
