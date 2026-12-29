import type { Artifact } from "@lucid/shared-types";
import { useEffect, useImperativeHandle, useRef, type Ref } from "react";
import { useTheme } from "./theme";

/** The same small remote control for YouTube and for files. */
export type PlayerHandle = { seek: (sec: number) => void };

type YTPlayer = {
  seekTo: (sec: number, allowSeekAhead: boolean) => void;
  playVideo: () => void;
  loadVideoById: (video: { videoId: string; startSeconds: number }) => void;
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

export function YouTubePlayer({ videoId, title, ref, onTime, onBlocked }: {
  videoId: string;
  title: string;
  ref: Ref<PlayerHandle>;
  /** Called about once a second while playing, and right after a jump. */
  onTime: (sec: number) => void;
  onBlocked?: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const control = useRef<PlayerHandle | null>(null);
  const events = useRef({ onTime, onBlocked });
  useEffect(() => {
    events.current = { onTime, onBlocked };
  });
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

    function jump(sec: number) {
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
    const report = () => events.current.onTime(player!.getCurrentTime());

    youtubeApi().then(
      (api) => {
        if (gone) return;
        new api.Player(frame, {
          events: {
            onReady: ({ target }) => {
              if (gone) return;
              player = target;
              if (waiting !== null) jump(waiting);
              waiting = null;
            },
            onStateChange: ({ data }) => {
              clearInterval(timer);
              if (data === PLAYING && player) {
                report();
                timer = window.setInterval(report, 500);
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
      frame.remove();
    };
    // The title only names the frame, so a new one must not restart the video.
  }, [videoId]);

  return <div ref={box} className="frame" />;
}

export function FilePlayer({ artifact, title, ref, onTime, poster }: {
  artifact: Artifact;
  title: string;
  ref: Ref<PlayerHandle>;
  onTime: (sec: number) => void;
  poster?: string;
}) {
  const media = useRef<HTMLVideoElement>(null);
  useImperativeHandle(ref, () => ({
    seek(sec) {
      const player = media.current!;
      player.currentTime = sec;
      onTime(sec);
      // Refused when the browser wants a click first. The position is still right.
      void player.play().catch(() => {});
    },
  }), [onTime]);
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
        onTimeUpdate={(event) => onTime(event.currentTarget.currentTime)}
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
