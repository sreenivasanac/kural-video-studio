import { clock, Companion, type Loadable } from "@lucid/companion-ui";
import type { Comments, ShowcaseVideo } from "@lucid/shared-types";
import { ArrowUpRight } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Brand } from "../components/Brand";
import { Credit } from "../components/Credit";
import { Listen } from "../components/Listen";
import { Strip } from "../components/Strip";
import { ThemeToggle } from "../components/ThemeToggle";
import { APP_NAME, REPO_URL, TITLE } from "../config";
import { api, messageOf } from "../lib/api";
import { commentsView, LOADING, ready } from "../lib/loadable";
import { YouTubePlayer, type PlayerHandle } from "../lib/player";
import { useSession } from "../lib/session";
import { useToast } from "../lib/toast";
import { useView } from "../lib/view";

const watchUrl = (id: string) => `https://www.youtube.com/watch?v=${id}`;

export default function Home() {
  const { state } = useSession();
  const [talks, setTalks] = useState<ShowcaseVideo[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    setError(null);
    api<ShowcaseVideo[]>("GET", "/showcase").then(setTalks, (problem) => setError(messageOf(problem)));
  }, []);
  useEffect(load, [load]);

  const signedIn = state.status === "in";
  return (
    <div className="wrap">
      <header className="top">
        <Brand />
        <nav aria-label="Site">
          <a className="top-link" href="#why">What it does</a>
          <a className="top-link" href={REPO_URL} target="_blank" rel="noopener noreferrer">
            GitHub <ArrowUpRight size={15} aria-hidden />
          </a>
          <ThemeToggle />
        </nav>
      </header>
      <main>
        <section className="pitch">
          <h1>{TITLE}</h1>
          <p>
            {APP_NAME} sits beside the video with the key ideas, a clickable summary, what viewers said, and a
            transcript in Tamil, Hindi, Sanskrit or English.
          </p>
          <div className="acts">
            <Link className="cta" to={signedIn ? "/app" : "/login"}>
              {signedIn ? "Open your library" : "Sign in to paste any URL"}
            </Link>
            <p className="quiet">
              {signedIn ? "You are signed in." : "Invite-only, or host it yourself."}
              <br />
              Extension coming soon.
            </p>
          </div>
        </section>
        {talks?.length ? (
          <Showcase talks={talks} />
        ) : error ? (
          <div className="pane-msg">
            <p>The sample talks didn't load. {error}</p>
            <button className="btn" onClick={load}>Try again</button>
          </div>
        ) : (
          <div className="hero" role="status" aria-label="Loading the sample talks">
            <div className="frame frame-wait" />
            <div className="side" />
          </div>
        )}
        <section className="why" id="why">
          <div>
            <h2>Know if it's worth the hour</h2>
            <p>
              Read the main ideas first. Every point links to the moment it was said, so you can check it or start
              watching from there.
            </p>
          </div>
          <div>
            <h2>Keep the original words</h2>
            <p>Talks that move between English, Tamil and Sanskrit stay readable, in the script you prefer.</p>
          </div>
          <div>
            <h2>Ask what was said</h2>
            <p>Type a question. The answer comes from the talk itself, with the moments to check it against.</p>
          </div>
        </section>
      </main>
      <footer className="foot">
        <span>Works with public YouTube and X videos, and your own files</span>
        <a className="lnk" href={REPO_URL} target="_blank" rel="noopener noreferrer">
          Free and open source, MIT licence
        </a>
      </footer>
    </div>
  );
}

function Showcase({ talks }: { talks: ShowcaseVideo[] }) {
  const [params, setParams] = useSearchParams();
  const talk = talks.find((item) => item.video_id === params.get("talk")) ?? talks[0]!;
  const id = talk.video_id;
  const [view, setView] = useView();
  const notify = useToast();
  const player = useRef<PlayerHandle>(null);
  const [now, setNow] = useState(0);
  const [blocked, setBlocked] = useState<string | null>(null);
  const [comments, setComments] = useState<Record<string, Loadable<Comments>>>({});

  const onSeek = useCallback((sec: number) => player.current?.seek(sec), []);
  useEffect(() => setNow(0), [id]);

  const wanted = view.tab === "comments" && !comments[id];
  useEffect(() => {
    if (!wanted) return;
    setComments((all) => ({ ...all, [id]: LOADING }));
    api<Comments>("GET", `/showcase/${id}/comments`).then(
      (found) => setComments((all) => ({ ...all, [id]: commentsView(found) })),
      (error) => setComments((all) => ({ ...all, [id]: { state: "message", message: messageOf(error) } })),
    );
  }, [wanted, id]);

  function choose(next: string) {
    setParams((old) => {
      const changed = new URLSearchParams(old);
      changed.set("talk", next);
      changed.delete("find");
      return changed;
    }, { replace: next === id, preventScrollReset: true });
  }

  const { start_sec, end_sec, segments, scripts } = talk.transcript;
  const canSeek = blocked === id ? null : onSeek;
  return (
    <>
      <section className="hero" aria-label="Try it on a real talk">
        <div>
          <YouTubePlayer ref={player} videoId={id} title={talk.label} onTime={setNow} onBlocked={() => setBlocked(id)} />
          <Credit title={talk.label} by={`${talk.speaker}, in ${talk.language}`} href={watchUrl(id)} site="YouTube" />
          <Strip
            waveform={talk.waveform}
            chapters={talk.summary.chapters}
            duration={talk.duration_sec}
            currentSec={now}
            onSeek={canSeek}
            showChapters={false}
          />
          <div className="talks" role="group" aria-label="Choose a talk">
            {talks.map((item) => (
              <button
                key={item.video_id}
                type="button"
                className="talk"
                aria-pressed={item.video_id === id}
                onClick={() => choose(item.video_id)}
              >
                <img src={`https://i.ytimg.com/vi/${item.video_id}/mqdefault.jpg`} alt="" width={76} height={43} />
                <span>
                  <b>{item.label}</b>
                  <span>{item.speaker}</span>
                </span>
              </button>
            ))}
          </div>
        </div>
        <div className="side">
          <Companion
            view={view}
            onView={setView}
            nativeLang={talk.native_lang}
            insights={ready(talk.insights[view.style]!)}
            summary={ready(talk.summary)}
            comments={comments[id] ?? LOADING}
            transcript={ready({
              segments,
              lines: scripts[talk.native_lang ? view.script : "codemix"]!,
              note: `A sample of the talk, from ${clock(start_sec)} to ${clock(end_sec)}. Sign in to read whole talks.`,
            })}
            onSeek={canSeek}
            currentSec={now}
            share={{ title: talk.label, url: location.href }}
            notify={notify}
            tune={() => (
              <div className="stack">
                <p className="quiet">
                  Signed in, you can tell {APP_NAME} what to look for, like "only the practical advice", and pick the
                  model that writes it.
                </p>
                <Link className="btn" to="/login">Sign in</Link>
              </div>
            )}
          />
        </div>
      </section>
      <Listen pace={talks.find((item) => item.pace)?.pace} dub={talks.find((item) => item.dub)?.dub} />
    </>
  );
}
