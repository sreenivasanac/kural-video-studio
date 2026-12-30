import type { Artifact, TimeMap } from "@lucid/shared-types";
import { useEffect, useImperativeHandle, useRef, type Ref } from "react";
import { driveFile, HOLD_MS, nearest, paceAt, TICK_MS, type LivePlan } from "./live-pace";
import { useTheme } from "./theme";
import { toOutput, toSource } from "./time-map";

/** The same small remote control for YouTube and for files. */
export type PlayerHandle = { seek: (sec: number) => void };
/** Where a player starts when it takes over from another one, and whether that one was playing. */
export type Start = { sec: number; playing: boolean };

type YTPlayer = {
  seekTo: (sec: number, allowSeekAhead: boolean) => void;
  playVideo: () => void;
  loadVideoById: (video: { videoId: string; startSeconds: number }) => void;
  cueVideoById: (video: { videoId: string; startSeconds: number }) => void;
  getAvailablePlaybackRates: () => number[];
  getPlaybackRate: () => number;
  setPlaybackRate: (rate: number) => void;
  getCurrentTime: () => number;
  getPlayerState: () => number;
};
type YTApi = {
  Player: new (
    frame: HTMLIFrameElement,
    options: { events: Record<string, (event: { data: number; target: YTPlayer }) => void> },
  ) => YTPlayer;
};
declare global {
  interface Window {
    YT?: YTApi;
    onYouTubeIframeAPIReady?: () => void;
  }
}

const NEVER_STARTED = [-1, 5]; // unstarted, cued
const PLAYING = 1;
/** The owner turned off embedding (101, 150), or YouTube refuses this page (153). */
const EMBED_OFF = [101, 150, 153];

let apiPromise: Promise<YTApi> | null = null;
function youtubeApi(): Promise<YTApi> {
  apiPromise ??= new Promise((resolve, reject) => {
    if (window.YT?.Player) return resolve(window.YT);
    window.onYouTubeIframeAPIReady = () => resolve(window.YT!);
    const script = document.createElement("script");
    script.src = "https://www.youtube.com/iframe_api";
    script.onerror = () => {
      apiPromise = null;
      script.remove();
      reject(new Error("YouTube's player script was blocked"));
    };
    document.head.append(script);
  });
  return apiPromise;
}

const embedUrl = (videoId: string, extra: Record<string, string> = {}) =>
  `https://www.youtube.com/embed/${videoId}?${new URLSearchParams({
    enablejsapi: "1", rel: "0", playsinline: "1", origin: location.origin, ...extra,
  })}`;

export function YouTubePlayer({ videoId, title, ref, start, plan, onTime, onPlaying, onRates, onBlocked }: {
  videoId: string;
  title: string;
  ref: Ref<PlayerHandle>;
  start?: Start;
  /** Natural Pace, or null to play as recorded. */
  plan?: LivePlan | null;
  /** Called a few times a second while playing, and right after a jump. */
  onTime: (sec: number) => void;
  onPlaying?: (playing: boolean) => void;
  /** The speeds this video can play at, once the player says. */
  onRates?: (rates: number[]) => void;
  onBlocked?: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const control = useRef<PlayerHandle | null>(null);
  const events = useRef({ onTime, onPlaying, onRates, onBlocked });
  const paceNow = useRef(plan);
  const from = useRef(start);
  const setRate = useRef<(() => void) | null>(null);
  useEffect(() => {
    events.current = { onTime, onPlaying, onRates, onBlocked };
    paceNow.current = plan;
  });
  // Turning Natural Pace off, or on while paused, shows in the player at once.
  useEffect(() => setRate.current?.(), [plan]);
  useImperativeHandle(ref, () => ({ seek: (sec) => control.current?.seek(sec) }), []);

  // The frame is made by hand: YouTube's script takes it over, and React must not manage it too.
  useEffect(() => {
    const frame = document.createElement("iframe");
    frame.title = `${title} on YouTube`;
    frame.referrerPolicy = "strict-origin-when-cross-origin";
    frame.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share";
    frame.allowFullscreen = true;
    frame.src = embedUrl(videoId);
    box.current!.append(frame);

    let gone = false;
    let player: YTPlayer | null = null;
    let waiting: number | null = null;
    let timer = 0;
    let heldUntil = 0;
    let last = 0;
    let paced = false;

    function jump(sec: number) {
      heldUntil = performance.now() + HOLD_MS;
      last = sec;
      // A player that never started ignores "play" right after a seek, so load it at that moment.
      if (NEVER_STARTED.includes(player!.getPlayerState())) player!.loadVideoById({ videoId, startSeconds: sec });
      else {
        player!.seekTo(sec, true);
        player!.playVideo();
      }
    }
    control.current = {
      seek(sec) {
        events.current.onTime(sec);
        if (player) jump(sec);
        else waiting = sec; // the script is still loading
      },
    };
    function rate(wanted: number) {
      // Asked each time: which speeds there are can change once the video itself has loaded.
      const offered = player!.getAvailablePlaybackRates();
      if (!offered.length) return;
      const speed = nearest(offered, wanted);
      if (player!.getPlaybackRate() !== speed) player!.setPlaybackRate(speed);
    }
    /** Only ever undo a speed Lucid set: a person may have picked their own in YouTube's menu. */
    setRate.current = () => {
      if (!player) return;
      if (paceNow.current) paced = true;
      else if (paced) paced = false;
      else return;
      rate(paceNow.current ? paceAt(paceNow.current, player.getCurrentTime()).rate : 1);
    };
    function tick() {
      const at = player!.getCurrentTime();
      const pace = paceNow.current;
      const now = performance.now();
      // A jump Lucid didn't make is the person using YouTube's own bar.
      if (Math.abs(at - last) > 2) heldUntil = now + HOLD_MS;
      last = at;
      if (pace) {
        const next = paceAt(pace, at);
        if (next.jump !== undefined && now >= heldUntil) {
          last = next.jump;
          player!.seekTo(next.jump, true);
        }
        rate(next.rate);
      }
      events.current.onTime(last);
    }

    youtubeApi().then(
      (api) => {
        if (gone) return;
        new api.Player(frame, {
          events: {
            onReady: ({ target }) => {
              if (gone) return;
              player = target;
              events.current.onRates?.(player.getAvailablePlaybackRates());
              setRate.current?.();
              if (waiting !== null) jump(waiting);
              else if (from.current?.playing) jump(from.current.sec);
              else if (from.current?.sec) player.cueVideoById({ videoId, startSeconds: from.current.sec });
              waiting = null;
            },
            onStateChange: ({ data }) => {
              clearInterval(timer);
              events.current.onPlaying?.(data === PLAYING);
              if (data === PLAYING && player) {
                setRate.current?.();
                tick();
                timer = window.setInterval(tick, TICK_MS.youtube);
              }
            },
            onError: ({ data }) => EMBED_OFF.includes(data) && events.current.onBlocked?.(),
          },
        });
      },
      () => {
        // No script (an ad blocker, usually). Reloading the frame at a moment still works.
        const reload = (sec: number) => {
          frame.src = embedUrl(videoId, { start: String(Math.floor(sec)), autoplay: "1" });
        };
        if (gone) return;
        control.current = { seek: (sec) => (events.current.onTime(sec), reload(sec)) };
        if (waiting !== null) reload(waiting);
      },
    );
    return () => {
      gone = true;
      clearInterval(timer);
      control.current = null;
      setRate.current = null;
      frame.remove();
    };
    // The title only names the frame, so a new one must not restart the video.
  }, [videoId]);

  return <div ref={box} className="frame" />;
}

export function FilePlayer({ artifact, title, ref, start, plan, timeMap, onTime, onPlaying, poster }: {
  artifact: Pick<Artifact, "id" | "kind">;
  title: string;
  ref: Ref<PlayerHandle>;
  start?: Start;
  /** Natural Pace, or null to play as recorded. */
  plan?: LivePlan | null;
  /** For a file whose pauses are already cut. Everything outside this player keeps the talk's own times. */
  timeMap?: TimeMap;
  onTime: (sec: number) => void;
  onPlaying?: (playing: boolean) => void;
  poster?: string;
}) {
  const media = useRef<HTMLVideoElement>(null);
  const heldUntil = useRef(0);
  const jumping = useRef(false); // the next "seeking" is Lucid's own
  const from = useRef(start);
  const paced = useRef(false);
  const here = (sec: number) => (timeMap ? toOutput(timeMap, sec) : sec);
  useImperativeHandle(ref, () => ({
    seek(sec) {
      const player = media.current!;
      player.currentTime = timeMap ? toOutput(timeMap, sec) : sec;
      onTime(sec);
      // Refused when the browser wants a click first. The position is still right.
      void player.play().catch(() => {});
    },
  }), [onTime, timeMap]);

  useEffect(() => {
    const player = media.current!;
    if (!plan) {
      // Only undo a speed Lucid set, not one picked in the browser's own menu.
      if (paced.current) player.playbackRate = 1;
      paced.current = false;
      return;
    }
    paced.current = true;
    player.preservesPitch = true;
    player.playbackRate = paceAt({ ...plan, cuts: [] }, player.currentTime).rate;
    const timer = setInterval(() => {
      if (player.paused || player.seeking) return;
      const before = player.currentTime;
      driveFile(player, plan, performance.now() < heldUntil.current);
      jumping.current ||= player.currentTime !== before;
    }, TICK_MS.file);
    return () => clearInterval(timer);
  }, [plan]);

  // A <video> also plays sound-only files, with the same controls.
  return (
    <div className={artifact.kind === "audio" ? "frame frame-audio" : "frame"}>
      <video
        ref={media}
        src={`/api/artifacts/${artifact.id}/stream`}
        aria-label={title}
        controls
        poster={poster}
        playsInline
        preload="metadata"
        onLoadedMetadata={({ currentTarget }) => {
          if (from.current?.sec) currentTarget.currentTime = here(from.current.sec);
          if (from.current?.playing) void currentTarget.play().catch(() => {});
          from.current = undefined;
        }}
        onSeeking={() => {
          if (!jumping.current) heldUntil.current = performance.now() + HOLD_MS;
          jumping.current = false;
        }}
        onPlay={() => onPlaying?.(true)}
        onPause={() => onPlaying?.(false)}
        onTimeUpdate={({ currentTarget }) => onTime(timeMap ? toSource(timeMap, currentTarget.currentTime) : currentTarget.currentTime)}
      />
    </div>
  );
}

export function PostEmbed({ postId }: { postId: string }) {
  const theme = useTheme();
  return (
    <div className="post">
      <iframe
        title="The post on X"
        src={`https://platform.twitter.com/embed/Tweet.html?${new URLSearchParams({ id: postId, theme, dnt: "true" })}`}
      />
    </div>
  );
}
