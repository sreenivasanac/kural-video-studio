import { clock, DEFAULT_VIEW } from "@lucid/companion-ui";
import type { VideoCard } from "@lucid/shared-types";
import { AudioLines, ChevronRight, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, messageOf } from "../lib/api";
import { isActive, useJobs } from "../lib/jobs";

const SITE = { youtube: "YouTube", x: "X", upload: "Your upload" } as const;
const SEARCH_DELAY_MS = 200;

/** A hit in what was said opens at that line, in the script it was found in. A hit in the title just opens the video. */
function linkTo(video: VideoCard, query: string) {
  if (!video.match) return `/app/v/${video.id}`;
  const view = new URLSearchParams({ tab: "transcript", find: query });
  if (video.match_script && video.match_script !== DEFAULT_VIEW.script) view.set("script", video.match_script);
  return `/app/v/${video.id}?${view}`;
}

export default function Library() {
  const [params, setParams] = useSearchParams();
  const query = params.get("q") ?? "";
  const [videos, setVideos] = useState<VideoCard[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [again, setAgain] = useState(0);
  const { byVideo, resynced } = useJobs();
  // Refetch when a job starts or ends, not on every progress step.
  const jobStates = Object.values(byVideo).map((job) => job.job_id + job.status).join();

  useEffect(() => {
    document.title = "Library, Lucid";
  }, []);
  useEffect(() => {
    const abort = new AbortController();
    const timer = setTimeout(() => {
      api<VideoCard[]>("GET", `/videos?q=${encodeURIComponent(query)}`, undefined, abort.signal).then(
        (found) => (setVideos(found), setError(null)),
        (problem) => problem.name !== "AbortError" && setError(messageOf(problem)),
      );
    }, query ? SEARCH_DELAY_MS : 0);
    return () => (clearTimeout(timer), abort.abort());
  }, [query, jobStates, resynced, again]);

  return (
    <main className="library">
      <div className="library-head">
        <h1>Library</h1>
        {(query || (videos && videos.length > 0)) && (
          <div className="find">
            <Search size={16} strokeWidth={1.75} aria-hidden />
            <input
              className="inp"
              type="search"
              aria-label="Search titles and everything said"
              placeholder="Search titles and everything said"
              value={query}
              onChange={(event) =>
                setParams(event.target.value ? { q: event.target.value } : {}, { replace: true })
              }
            />
          </div>
        )}
      </div>
      {error && (
        <div className="pane-msg" role="alert">
          <p>{error}</p>
          <button className="btn" onClick={() => setAgain(again + 1)}>Try again</button>
        </div>
      )}
      {!videos && !error && (
        <div className="cards" role="status" aria-label="Loading your library">
          {[0, 1, 2, 3].map((i) => <div key={i} className="card card-wait"><span /><span /></div>)}
        </div>
      )}
      {videos?.length === 0 &&
        (query ? (
          <p className="empty">Nothing in your library mentions “{query}”.</p>
        ) : (
          <div className="empty">
            <h2>Add your first talk</h2>
            <p>
              Paste a YouTube or X address above and choose Analyze, or upload a file. Its ideas, summary and
              transcript stay here for you to come back to.
            </p>
          </div>
        ))}
      <ul className="cards">
        {videos?.map((video) => {
          const job = byVideo[video.id];
          const working = isActive(job) || video.status === "queued" || video.status === "working";
          return (
            <li key={video.id}>
              <Link className="card" to={linkTo(video, query)}>
                {video.platform === "youtube" ? (
                  <img src={`https://i.ytimg.com/vi/${video.source_id}/mqdefault.jpg`} alt="" loading="lazy" />
                ) : (
                  <span className="card-art"><AudioLines size={22} strokeWidth={1.75} aria-hidden /></span>
                )}
                <span className="card-text">
                  <b>{video.title}</b>
                  <span className="quiet">{video.channel || SITE[video.platform]}</span>
                  {video.match && <span className="card-match">“{video.match}”</span>}
                  {working && <span className="card-state">{job?.label || "Waiting to start"}</span>}
                  {!working && video.status === "failed" && <span className="card-state bad">Needs attention</span>}
                </span>
                {video.duration_sec > 0 && <span className="num quiet">{clock(video.duration_sec)}</span>}
                <ChevronRight size={18} strokeWidth={1.75} aria-hidden />
              </Link>
            </li>
          );
        })}
      </ul>
    </main>
  );
}
