import { clock, Drawer, Text, Tip } from "@lucid/companion-ui";
import type { CarEpisode, Feed } from "@lucid/shared-types";
import {
  Check, CloudOff, Download, ListMusic, Pause, Play, Podcast, RotateCcw, RotateCw, SkipBack, SkipForward,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Strip } from "../components/Strip";
import { api, ApiError, messageOf } from "../lib/api";
import { useMediaSession } from "../lib/media-session";
import { canSave, offlineEpisodes, rememberSeen, removeEpisode, savedEpisodes, saveEpisode } from "../lib/offline-audio";
import { useToast } from "../lib/toast";

/** By episode: saved on this device, or how much of it has arrived (0 to 1). */
type Saved = Record<string, true | number>;

const BACK = 15;
const AHEAD = 30;
const SPEEDS = [1, 1.25, 1.5, 0.75];
const placeKey = (id: string) => `lucid-car-place:${id}`;
/** A signal too weak to answer in this time counts as no connection, so the saved episodes open. */
const PATIENCE_MS = 15_000;
const lost = (problem: unknown) =>
  (problem instanceof ApiError && problem.code === "offline") || (problem as Error).name === "TimeoutError";

/** `cutOff`: the app opened without a connection, so only this page works and nothing is asked of the server.
 *  `kept` stands in for what is saved on this device, for the /states page. */
export default function CarListen({ cutOff = false, kept }: { cutOff?: boolean; kept?: Saved }) {
  const [episodes, setEpisodes] = useState<CarEpisode[] | null>(null);
  const [feed, setFeed] = useState<Feed | null>(null);
  const [error, setError] = useState<string | null>(null);
  /** Saved here, and no longer on the server. */
  const [onlyHere, setOnlyHere] = useState<string[]>([]);
  const [offline, setOffline] = useState(cutOff);
  const [saved, setSaved] = useState<Saved>(kept ?? {});
  const notify = useToast();

  const load = useCallback(async () => {
    setError(null);
    if (!cutOff) {
      try {
        const found = await api<CarEpisode[]>("GET", "/car/episodes", undefined, AbortSignal.timeout(PATIENCE_MS));
        const left = (await savedEpisodes().catch(() => [])).filter(({ id }) => !found.some((one) => one.id === id));
        setOnlyHere(left.map(({ id }) => id));
        setEpisodes([...found, ...left]);
        setOffline(false);
        // An extra: without it, being offline only hides the names of the episodes that aren't saved.
        rememberSeen(found).catch(() => {});
        // The feed is an extra too: without it the episodes still play.
        api<Feed>("GET", "/rss").then(setFeed, () => setFeed(null));
        return;
      } catch (problem) {
        if (!lost(problem)) return setError(messageOf(problem));
      }
    }
    setOffline(true);
    const here = await offlineEpisodes().catch(() => []);
    setEpisodes((now) => now ?? here); // what is on the screen, and may be playing, stays
  }, [cutOff]);
  useEffect(() => {
    document.title = "Car Listen, Lucid";
    void load();
  }, [load]);
  useEffect(() => {
    if (kept) return;
    savedEpisodes().then((all) => setSaved(Object.fromEntries(all.map(({ id }) => [id, true]))), () => {});
  }, [kept]);
  useEffect(() => {
    const gone = () => setOffline(true);
    const back = () => void load();
    window.addEventListener("offline", gone);
    window.addEventListener("online", back);
    return () => {
      window.removeEventListener("offline", gone);
      window.removeEventListener("online", back);
    };
  }, [load]);

  async function pin(episode: CarEpisode) {
    const pinned = !episode.pinned;
    try {
      await api("PATCH", `/artifacts/${episode.id}`, { pinned });
      setEpisodes((all) => all!.map((one) => (one.id === episode.id ? { ...one, pinned } : one)));
      notify(pinned ? "Added to your podcast feed" : "Removed from your podcast feed. Lucid may delete it when space runs low.");
    } catch (problem) {
      notify(messageOf(problem));
    }
  }
  async function save(episode: CarEpisode) {
    const put = (state?: true | number) => setSaved(({ [episode.id]: _, ...rest }) => (state === undefined ? rest : { ...rest, [episode.id]: state }));
    try {
      if (saved[episode.id] === true) {
        await removeEpisode(episode.id);
        put();
        if (onlyHere.includes(episode.id)) setEpisodes((all) => all!.filter(({ id }) => id !== episode.id));
        return notify("Removed from this device");
      }
      put(0);
      let shown = 0;
      await saveEpisode(episode, (share) => share - shown >= 0.01 && put((shown = share)));
      put(true);
      notify("Saved on this device. It plays without a connection.");
    } catch (problem) {
      put();
      notify(messageOf(problem));
    }
  }

  if (error && !episodes) {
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
  if (offline && !episodes.some(({ id }) => saved[id] === true)) {
    return (
      <main className="car car-msg">
        <div className="empty">
          <h1>You're offline</h1>
          <p>No episode is saved on this device. When you're connected, choose Save offline on the ones you want for the drive.</p>
          <Reconnect />
        </div>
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
  return <Player {...{ episodes, feed, offline, cutOff, saved, onlyHere }} onSave={canSave() ? save : null} onPin={pin} />;
}

const Reconnect = () => <button className="btn" onClick={() => window.location.reload()}>Try again</button>;

type PlayerProps = {
  episodes: CarEpisode[];
  feed: Feed | null;
  offline: boolean;
  cutOff: boolean;
  saved: Saved;
  onlyHere: string[];
  /** Null when this browser can't keep files. */
  onSave: ((episode: CarEpisode) => void) | null;
  onPin: (episode: CarEpisode) => void;
};

function Player({ episodes, feed, offline, cutOff, saved, onlyHere, onSave, onPin }: PlayerProps) {
  const [params, setParams] = useSearchParams();
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [listing, setListing] = useState(false);
  const can = (episode: CarEpisode) => !offline || saved[episode.id] === true;
  const asked = episodes.find((one) => one.id === params.get("episode"));
  const episode = asked ?? episodes.find(can) ?? episodes[0]!;
  const [broken, setBroken] = useState(false);
  const [at, setAt] = useState(0);
  const wanted = useRef(false); // an episode picked while another plays starts by itself
  useEffect(() => {
    let place: string | null = null;
    try {
      place = localStorage.getItem(placeKey(episode.id));
    } catch {
      // Storage is blocked: start at the beginning.
    }
    setAt(Number(place ?? 0));
    setBroken(false);
    setPlaying(false); // the last player is gone, and says nothing about stopping
    if (wanted.current) void audio.current!.play().catch(() => {});
    wanted.current = false;
  }, [episode.id]);

  const length = episode.duration_ms / 1000;
  const go = (sec: number) => {
    const next = Math.min(length - 1, Math.max(0, sec));
    // Before anything has loaded there is nowhere to go yet: `at` is applied when it has.
    if (audio.current!.readyState > 0) audio.current!.currentTime = next;
    setAt(next);
  };
  const here = Math.max(0, episode.chapters.findLastIndex((chapter) => chapter.start <= at + 0.5));
  const line = Math.max(0, episode.lines.findLastIndex((one) => one.start <= at + 0.5));
  const play = () => void audio.current!.play().catch(() => {}); // refused, or stopped by the next tap
  const pause = () => audio.current!.pause();
  const previous = here > 0 ? () => go(episode.chapters[here - 1]!.start) : undefined;
  const next = here < episode.chapters.length - 1 ? () => go(episode.chapters[here + 1]!.start) : undefined;
  useMediaSession({ title: episode.title, artist: episode.speaker, playing, at, length, speed }, {
    play, pause, back: (sec = BACK) => go(at - sec), ahead: (sec = AHEAD) => go(at + sec), seek: go, previous, next,
  });
  const open = (picked: CarEpisode) => {
    wanted.current = playing && picked.id !== episode.id;
    setParams({ episode: picked.id }, { replace: true });
    setListing(false);
  };

  const list = (
    <Episodes {...{ episodes, episode, offline, saved, onlyHere, feed, can }} onOpen={open} />
  );
  const transport = (
    <div className="transport">
      <button type="button" aria-label="Previous chapter" disabled={!previous} onClick={previous}>
        <SkipBack size={26} strokeWidth={1.75} aria-hidden />
      </button>
      <button type="button" aria-label="Back 15 seconds" onClick={() => go(at - BACK)}>
        <RotateCcw size={38} strokeWidth={1.5} aria-hidden /><span className="num">{BACK}</span>
      </button>
      <button type="button" className="play" aria-label={playing ? "Pause" : "Play"} disabled={!can(episode)} onClick={playing ? pause : play}>
        {playing ? <Pause size={36} fill="currentColor" strokeWidth={0} aria-hidden /> : <Play size={36} fill="currentColor" strokeWidth={0} aria-hidden />}
      </button>
      <button type="button" aria-label="Forward 30 seconds" onClick={() => go(at + AHEAD)}>
        <RotateCw size={38} strokeWidth={1.5} aria-hidden /><span className="num">{AHEAD}</span>
      </button>
      <button type="button" aria-label="Next chapter" disabled={!next} onClick={next}>
        <SkipForward size={26} strokeWidth={1.75} aria-hidden />
      </button>
    </div>
  );
  const kept = saved[episode.id];
  const gone = onlyHere.includes(episode.id);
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
      <button type="button" aria-pressed={kept === true} disabled={(offline && kept !== true) || !onSave || typeof kept === "number"} onClick={() => onSave?.(episode)}>
        {kept === true ? <Check size={22} strokeWidth={1.75} aria-hidden /> : <Download size={22} strokeWidth={1.75} aria-hidden />}
        {kept === true ? "Saved" : typeof kept === "number" ? <span>Saving <span className="num">{Math.round(kept * 100)}%</span></span> : "Save offline"}
      </button>
      <button type="button" aria-pressed={episode.pinned && !gone} disabled={offline || !feed?.available || gone} onClick={() => onPin(episode)}>
        <Podcast size={22} strokeWidth={1.75} aria-hidden />
        {gone ? "Only on this device" : episode.pinned ? "In podcast" : "Add to podcast"}
      </button>
    </div>
  );
  const media = (
    <audio
      key={episode.id}
      ref={audio}
      src={`/api/artifacts/${episode.id}/stream`}
      preload="none"
      onLoadedMetadata={({ currentTarget }) => {
        currentTarget.currentTime = at;
        currentTarget.playbackRate = speed;
      }}
      onPlay={() => (setPlaying(true), setBroken(false))}
      onPause={() => setPlaying(false)}
      onError={() => (setPlaying(false), setBroken(true))}
      onTimeUpdate={({ currentTarget }) => {
        setAt(currentTarget.currentTime);
        try {
          localStorage.setItem(placeKey(episode.id), String(currentTarget.currentTime));
        } catch {
          // Storage is blocked: keep playing without remembering the position.
        }
      }}
      onEnded={() => {
        setPlaying(false);
        setAt(0);
        try {
          localStorage.removeItem(placeKey(episode.id)); // the next listen starts at the beginning
        } catch {
          // Storage is blocked: nothing was stored.
        }
      }}
    />
  );
  const online = useOnline();
  const notice = offline && (
    <div className="car-offline" role="status">
      <CloudOff size={18} strokeWidth={1.75} aria-hidden />
      <span>{cutOff && online ? "You're connected again." : "You're offline. Saved episodes still play."}</span>
      {/* Not by itself: opening the full app stops what is playing. */}
      {cutOff && online && <button className="btn sm" onClick={() => window.location.reload()}>Open the full app</button>}
    </div>
  );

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
          ) : broken ? (
            <p className="now" role="alert">This episode didn't play. Its file may be gone. Render the car audio again to bring it back.</p>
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

/** Whether the browser thinks there is a connection. */
const useOnline = () =>
  useSyncExternalStore(
    (changed) => {
      window.addEventListener("online", changed);
      window.addEventListener("offline", changed);
      return () => {
        window.removeEventListener("online", changed);
        window.removeEventListener("offline", changed);
      };
    },
    () => navigator.onLine,
  );

function Episodes({ episodes, episode, offline, saved, onlyHere, feed, can, onOpen }: {
  episodes: CarEpisode[];
  episode: CarEpisode;
  offline: boolean;
  saved: Saved;
  onlyHere: string[];
  feed: Feed | null;
  can: (episode: CarEpisode) => boolean;
  onOpen: (episode: CarEpisode) => void;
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
                <span className="quiet">{!can(one) ? "Not saved on this device" : onlyHere.includes(one.id) ? "Only on this device" : one.speaker}</span>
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
