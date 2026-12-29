import { clock, Drawer, Text, Tip } from "@lucid/companion-ui";
import type { Chapter, Lang } from "@lucid/shared-types";
import {
  Check, CloudOff, Download, ListMusic, Pause, Play, Podcast, RotateCcw, RotateCw, SkipBack, SkipForward,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Strip } from "../components/Strip";
import { api, messageOf } from "../lib/api";
import { useToast } from "../lib/toast";

/* The Phase 2 shapes from the plan. Every time here is a place in the paced audio, not in the original talk. */
export type Episode = {
  id: string;
  video_id: string;
  title: string;
  speaker: string;
  native_lang: Lang | null;
  duration_ms: number;
  pinned: boolean;
  chapters: Chapter[];
  lines: { start: number; text: string }[];
};
export type Feed = { available: boolean; reason?: string; feed_url?: string };
/** By episode: saved on this device, or how much of it has arrived (0 to 1). */
export type Saved = Record<string, true | number>;

const BACK = 15;
const AHEAD = 30;
const SPEEDS = [1, 1.25, 1.5, 0.75];
const placeKey = (id: string) => `lucid-car-place:${id}`;

export default function CarListen({ layout = "player", offline = false, saved = {}, onSave }: {
  layout?: "player" | "queue";
  offline?: boolean;
  saved?: Saved;
  onSave?: (episode: Episode) => void;
}) {
  const [episodes, setEpisodes] = useState<Episode[] | null>(null);
  const [feed, setFeed] = useState<Feed | null>(null);
  const [error, setError] = useState<string | null>(null);
  const notify = useToast();
  const load = useCallback(() => {
    setError(null);
    api<Episode[]>("GET", "/car/episodes").then(setEpisodes, (problem) => setError(messageOf(problem)));
    // The feed is an extra: without it the episodes still play.
    api<Feed>("GET", "/rss").then(setFeed, () => setFeed(null));
  }, []);
  useEffect(() => {
    document.title = "Car Listen, Lucid";
    load();
  }, [load]);

  async function pin(episode: Episode) {
    const pinned = !episode.pinned;
    try {
      await api("PATCH", `/artifacts/${episode.id}`, { pinned });
      setEpisodes((all) => all!.map((one) => (one.id === episode.id ? { ...one, pinned } : one)));
      notify(pinned ? "Added to your podcast feed" : "Removed from your podcast feed. Lucid may delete it when space runs low.");
    } catch (problem) {
      notify(messageOf(problem));
    }
  }

  if (error) {
    return (
      <main className="car car-msg">
        <div className="empty">
          <h1>Your episodes didn't load</h1>
          <p>{error}</p>
          <button className="btn" onClick={load}>Try again</button>
        </div>
      </main>
    );
  }
  if (!episodes) {
    return (
      <main className="car car-wait" role="status" aria-label="Loading your episodes">
        <div className="car-now"><span /><span /><span /><span className="round" /></div>
        <div className="car-list" />
      </main>
    );
  }
  if (!episodes.length) {
    return (
      <main className="car car-msg">
        <div className="empty">
          <h1>No Car Audio episodes yet</h1>
          <p>Open a talk in your library and choose Render Car Audio. It plays here, and in your podcast app.</p>
          <Link className="btn" to="/app">Go to the library</Link>
        </div>
      </main>
    );
  }
  return <Player {...{ episodes, feed, layout, offline, saved, onSave }} onPin={pin} />;
}

type PlayerProps = {
  episodes: Episode[];
  feed: Feed | null;
  layout: "player" | "queue";
  offline: boolean;
  saved: Saved;
  onSave?: (episode: Episode) => void;
  onPin: (episode: Episode) => void;
};

function Player({ episodes, feed, layout, offline, saved, onSave, onPin }: PlayerProps) {
  const [params, setParams] = useSearchParams();
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [listing, setListing] = useState(false);
  const can = (episode: Episode) => !offline || saved[episode.id] === true;
  const asked = episodes.find((one) => one.id === params.get("episode"));
  const episode = asked ?? episodes.find(can) ?? episodes[0]!;
  const [at, setAt] = useState(0);
  useEffect(() => setAt(Number(localStorage.getItem(placeKey(episode.id)) ?? 0)), [episode.id]);

  const length = episode.duration_ms / 1000;
  const go = (sec: number) => {
    const next = Math.min(length - 1, Math.max(0, sec));
    if (audio.current) audio.current.currentTime = next;
    setAt(next);
  };
  const here = Math.max(0, episode.chapters.findLastIndex((chapter) => chapter.start <= at + 0.5));
  const line = Math.max(0, episode.lines.findLastIndex((one) => one.start <= at + 0.5));
  const toggle = () => (playing ? audio.current!.pause() : void audio.current!.play().catch(() => setPlaying(false)));
  const open = (next: Episode) => {
    setParams({ episode: next.id }, { replace: true });
    setListing(false);
  };

  const list = (
    <Episodes {...{ episodes, episode, offline, saved, feed, can }} onOpen={open} />
  );
  const transport = (
    <div className="transport">
      <button type="button" aria-label="Previous chapter" disabled={here === 0} onClick={() => go(episode.chapters[here - 1]!.start)}>
        <SkipBack size={26} strokeWidth={1.75} aria-hidden />
      </button>
      <button type="button" aria-label="Back 15 seconds" onClick={() => go(at - BACK)}>
        <RotateCcw size={38} strokeWidth={1.5} aria-hidden /><span className="num">{BACK}</span>
      </button>
      <button type="button" className="play" aria-label={playing ? "Pause" : "Play"} disabled={!can(episode)} onClick={toggle}>
        {playing ? <Pause size={36} fill="currentColor" strokeWidth={0} aria-hidden /> : <Play size={36} fill="currentColor" strokeWidth={0} aria-hidden />}
      </button>
      <button type="button" aria-label="Forward 30 seconds" onClick={() => go(at + AHEAD)}>
        <RotateCw size={38} strokeWidth={1.5} aria-hidden /><span className="num">{AHEAD}</span>
      </button>
      <button type="button" aria-label="Next chapter" disabled={here >= episode.chapters.length - 1} onClick={() => go(episode.chapters[here + 1]!.start)}>
        <SkipForward size={26} strokeWidth={1.75} aria-hidden />
      </button>
    </div>
  );
  const kept = saved[episode.id];
  const extras = (
    <div className="car-extras">
      <button
        type="button"
        onClick={() => {
          const next = SPEEDS[(SPEEDS.indexOf(speed) + 1) % SPEEDS.length]!;
          setSpeed(next);
          audio.current!.playbackRate = next;
        }}
      >
        <span className="num speed">{speed}x</span> Speed
      </button>
      <button type="button" aria-pressed={kept === true} disabled={offline || typeof kept === "number"} onClick={() => onSave?.(episode)}>
        {kept === true ? <Check size={22} strokeWidth={1.75} aria-hidden /> : <Download size={22} strokeWidth={1.75} aria-hidden />}
        {kept === true ? "Saved" : typeof kept === "number" ? <span>Saving <span className="num">{Math.round(kept * 100)}%</span></span> : "Save offline"}
      </button>
      <button type="button" aria-pressed={episode.pinned} disabled={offline || !feed?.available} onClick={() => onPin(episode)}>
        <Podcast size={22} strokeWidth={1.75} aria-hidden />
        {episode.pinned ? "In podcast" : "Add to podcast"}
      </button>
    </div>
  );
  const media = (
    <audio
      key={episode.id}
      ref={audio}
      src={`/api/artifacts/${episode.id}/stream`}
      preload="none"
      onPlay={() => setPlaying(true)}
      onPause={() => setPlaying(false)}
      onTimeUpdate={(event) => {
        setAt(event.currentTarget.currentTime);
        localStorage.setItem(placeKey(episode.id), String(event.currentTarget.currentTime));
      }}
    />
  );
  const notice = offline && (
    <p className="car-offline" role="status"><CloudOff size={18} strokeWidth={1.75} aria-hidden /> You're offline. Saved episodes still play.</p>
  );

  if (layout === "queue") {
    return (
      <main className="car queue">
        {media}
        {notice}
        <h1>Car Listen</h1>
        {list}
        <section className="dock" aria-label="Now playing">
          <h2><Text lang={episode.native_lang}>{episode.title}</Text></h2>
          <Strip waveform={null} chapters={episode.chapters} duration={length} currentSec={at} onSeek={go} showChapters={false} />
          {transport}
          {extras}
        </section>
      </main>
    );
  }
  return (
    <main className="car">
      {media}
      <section className="car-now" aria-label="Now playing">
        {notice}
        <div className="car-head">
          <div>
            <h1><Text lang={episode.native_lang}>{episode.title}</Text></h1>
            <p>{episode.speaker}</p>
          </div>
          <button type="button" className="btn car-open" onClick={() => setListing(true)}>
            <ListMusic size={20} strokeWidth={1.75} aria-hidden /> Episodes
          </button>
        </div>
        <div className="car-lines">
          {!can(episode) ? (
            <p className="now">This episode isn't saved on this device. Connect to play it.</p>
          ) : episode.lines.length ? (
            [line - 1, line, line + 1].map((i) => (
              <p key={i} className={i === line ? "now" : ""} aria-hidden={i === line ? undefined : true}>
                {episode.lines[i] && <Text lang={episode.native_lang}>{episode.lines[i].text}</Text>}
              </p>
            ))
          ) : (
            <p>This talk has no transcript to follow.</p>
          )}
        </div>
        <div className="car-controls">
          <p className="car-chapter"><Text lang={episode.native_lang}>{episode.chapters[here]?.title ?? ""}</Text></p>
          <Strip waveform={null} chapters={episode.chapters} duration={length} currentSec={at} onSeek={go} showChapters={false} />
          {transport}
          {extras}
        </div>
      </section>
      <aside className="car-list" aria-label="Episodes">
        <h2>Episodes</h2>
        {list}
      </aside>
      <Drawer open={listing} onClose={() => setListing(false)} title="Episodes">{list}</Drawer>
    </main>
  );
}

function Episodes({ episodes, episode, offline, saved, feed, can, onOpen }: {
  episodes: Episode[];
  episode: Episode;
  offline: boolean;
  saved: Saved;
  feed: Feed | null;
  can: (episode: Episode) => boolean;
  onOpen: (episode: Episode) => void;
}) {
  const notify = useToast();
  async function copy() {
    await navigator.clipboard.writeText(feed!.feed_url!).then(
      () => notify("Podcast link copied. Paste it into your podcast app."),
      () => notify("Your browser blocked copying. Copy the link in Settings instead."),
    );
  }
  return (
    <>
      <ul className="eps">
        {episodes.map((one) => (
          <li key={one.id}>
            <button type="button" className="ep" aria-current={one.id === episode.id ? "true" : undefined} disabled={!can(one)} onClick={() => onOpen(one)}>
              <span className="ep-text">
                <b><Text lang={one.native_lang}>{one.title}</Text></b>
                <span className="quiet">{can(one) ? one.speaker : "Not saved on this device"}</span>
              </span>
              {!offline && saved[one.id] === true && (
                <Tip text="Saved on this device"><Check size={17} strokeWidth={2} role="img" aria-label="Saved on this device" /></Tip>
              )}
              <span className="num quiet">{clock(one.duration_ms / 1000)}</span>
            </button>
          </li>
        ))}
      </ul>
      {feed && !offline && (
        <div className="car-feed">
          {feed.available ? (
            <button type="button" className="btn" onClick={copy}><Podcast size={18} strokeWidth={1.75} aria-hidden /> Copy podcast link</button>
          ) : (
            <p className="quiet">{feed.reason}</p>
          )}
        </div>
      )}
    </>
  );
}
