import { useEffect, useRef } from "react";

type Controls = {
  play: () => void;
  pause: () => void;
  back: (sec?: number) => void;
  ahead: (sec?: number) => void;
  seek: (sec: number) => void;
  /** Undefined when there is no chapter that way, so the car's screen doesn't offer it. */
  previous?: () => void;
  next?: () => void;
};

/** The lock screen, the car's display and the steering wheel's buttons. */
export function useMediaSession({ title, artist, playing, at, length, speed }: {
  title: string; artist: string; playing: boolean; at: number; length: number; speed: number;
}, controls: Controls) {
  const latest = useRef(controls);
  useEffect(() => {
    latest.current = controls;
  });
  const session = "mediaSession" in navigator ? navigator.mediaSession : null;

  useEffect(() => {
    if (!session) return;
    session.metadata = new MediaMetadata({
      title, artist, album: "Lucid Car Listen", artwork: [{ src: "/icon-512.png", sizes: "512x512", type: "image/png" }],
    });
    return () => {
      session.metadata = null;
    };
  }, [session, title, artist]);

  const canPrevious = Boolean(controls.previous);
  const canNext = Boolean(controls.next);
  useEffect(() => {
    if (!session) return;
    const handlers: [MediaSessionAction, MediaSessionActionHandler | null][] = [
      ["play", () => latest.current.play()],
      ["pause", () => latest.current.pause()],
      ["seekbackward", ({ seekOffset }) => latest.current.back(seekOffset ?? undefined)],
      ["seekforward", ({ seekOffset }) => latest.current.ahead(seekOffset ?? undefined)],
      ["seekto", ({ seekTime }) => seekTime !== undefined && latest.current.seek(seekTime)],
      ["previoustrack", canPrevious ? () => latest.current.previous?.() : null],
      ["nexttrack", canNext ? () => latest.current.next?.() : null],
    ];
    const set = (action: MediaSessionAction, handler: MediaSessionActionHandler | null) => {
      try {
        session.setActionHandler(action, handler);
      } catch {
        // This browser doesn't know the action. The others still work.
      }
    };
    handlers.forEach(([action, handler]) => set(action, handler));
    return () => handlers.forEach(([action]) => set(action, null));
  }, [session, canPrevious, canNext]);

  useEffect(() => {
    if (!session) return;
    session.playbackState = playing ? "playing" : "paused";
    if (length > 0) session.setPositionState?.({ duration: length, position: Math.min(at, length), playbackRate: speed });
  }, [session, playing, at, length, speed]);
}
