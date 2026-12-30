import { Companion, Dialog, Select, SwitchRow, type Loadable } from "@lucid/companion-ui";
import type { Ask, Ingest, Insights, Job, Lang, Overrides, Summary, TimeMap, Video } from "@lucid/shared-types";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Credit } from "../components/Credit";
import { PaceDrawer } from "../components/PaceDrawer";
import { PaceShelf, type Version } from "../components/PaceShelf";
import { Strip } from "../components/Strip";
import { TuneForm } from "../components/TuneForm";
import { UPLOAD_TYPES } from "../config";
import { api, ApiError, messageOf } from "../lib/api";
import { isActive, useJobs } from "../lib/jobs";
import { livePlan, longPauses, type Surface } from "../lib/live-pace";
import { useModels } from "../lib/models";
import { useModules } from "../lib/modules";
import { PRESETS, type RenderKind } from "../lib/pace";
import { usePaid } from "../lib/paid";
import { FilePlayer, PostEmbed, YouTubePlayer, type PlayerHandle } from "../lib/player";
import { saveQueue } from "../lib/save-queue";
import { covers } from "../lib/time-map";
import { useToast } from "../lib/toast";
import { useUploads } from "../lib/upload-state";
import { LANGUAGES, useCompanion, useVideo } from "../lib/video";
import { useView } from "../lib/view";

/** Whether Natural Pace is on, on this device. */
const LIVE_KEY = "lucid-live-pace";

/** `tuning` opens the drawer from the start, for the /states page. */
export default function VideoPage({ tuning }: { tuning?: boolean }) {
  const id = useParams().id!;
  const { video, error, reload, setVideo, job, renders } = useVideo(id);
  if (error && !video) {
    return (
      <main className="library">
        <div className="empty">
          <h1>{error.missing ? "This video isn't in your library" : "This video didn't load"}</h1>
          <p>{error.missing ? "It may have been deleted. Paste its address above to add it again." : error.message}</p>
          {error.missing ? (
            <Link className="btn" to="/app">Back to the library</Link>
          ) : (
            <button className="btn" onClick={reload}>Try again</button>
          )}
        </div>
      </main>
    );
  }
  if (!video) {
    return (
      <div className="studio" role="status" aria-label="Loading the video">
        <div className="stage"><div className="in"><div className="frame frame-wait" /></div></div>
        <div className="comp" />
      </div>
    );
  }
  // A new key per video: nothing written for one talk can show up on another.
  return <Studio key={id} video={{ ...video, job }} renders={renders} onChange={setVideo} reload={reload} tuningAtFirst={tuning} />;
}

/** Can't be fixed by trying again, only by giving Lucid the file. */
const NEEDS_FILE = ["blocked", "private", "deleted", "age_restricted", "region_blocked", "not_a_video", "fetch_failed", "no_captions", "needs_upload", "unlisted"];
/** There is nothing to pace: Lucid may not have it, or it isn't a video. */
const NOTHING_THERE = ["private", "deleted", "unlisted", "not_a_video"];
const NEEDS_KEY = ["missing_key", "key_rejected", "quota"];

function Studio({ video, renders, onChange, reload, tuningAtFirst = false }: {
  video: Video;
  renders: Job[];
  onChange: (video: Video) => void;
  reload: () => Promise<void>;
  tuningAtFirst?: boolean;
}) {
  const [view, setView] = useView();
  const { modelFor } = useModels();
  const modelId = modelFor(video.id, video.model_id);
  const paid = usePaid();
  const notify = useToast();
  const navigate = useNavigate();
  const uploads = useUploads();
  const { connected } = useJobs();
  const { job, artifact } = video;
  const player = useRef<PlayerHandle>(null);
  const file = useRef<HTMLInputElement>(null);
  /** Whether the file being picked is for reading the talk, or only for playing and rendering it. */
  const toRead = useRef(false);
  const pickFile = (read: boolean) => {
    toRead.current = read;
    file.current!.click();
  };
  const [now, setNow] = useState(0);
  const [embedOff, setEmbedOff] = useState(!video.embeddable);
  const location = useLocation();
  const [duplicate, setDuplicate] = useState(Boolean(location.state?.duplicate));
  const [deleting, setDeleting] = useState(false);
  const [problem, setProblem] = useState<{ message: string; code?: string; reading?: boolean } | null>(null);

  useEffect(() => {
    document.title = `${video.title}, Lucid`;
  }, [video.title]);
  // Adding a video twice lands on this same page, so the notice follows the latest visit.
  useEffect(() => setDuplicate(Boolean(location.state?.duplicate)), [location.key, location.state]);

  // Which file plays is in the address, so a reload or a shared link keeps it.
  const [params, setParams] = useSearchParams();
  const modules = useModules();
  const faster = params.get("play") === "faster" && modules.files ? video.paced_mp4 : null;
  const [live, setLive] = useState(() => {
    try {
      return localStorage.getItem(LIVE_KEY) !== "off";
    } catch {
      return true;
    }
  });
  const [tuning, setTuning] = useState(tuningAtFirst);
  const [rates, setRates] = useState<number[]>();

  // The player of the original: YouTube's, a file, or nothing Lucid can control.
  const embed = video.platform === "youtube" && !embedOff;
  const surface: Surface | null = embed ? "youtube" : artifact ? "file" : null;
  const map = video.silence_map;
  const pacing = video.effective_pacing;
  const plan = useMemo(
    () => (map && surface && live && modules.pace ? livePlan(map, pacing, surface, rates) : null),
    [map, pacing, surface, live, modules.pace, rates],
  );
  const version: Version = faster ? "faster" : plan ? "live" : "original";
  const canSeek = surface !== null || faster !== null;

  const playFaster = useCallback((on: boolean) => {
    setParams((now) => {
      const address = new URLSearchParams(now);
      if (on) address.set("play", "faster");
      else address.delete("play");
      return address;
    }, { replace: true, preventScrollReset: true });
  }, [setParams]);

  // The faster file has its own clock. Times on this page stay the talk's own, and this turns one into the other.
  const [timeMap, setTimeMap] = useState<{ id: string; map: TimeMap } | null>(null);
  const fasterId = faster?.id;
  useEffect(() => {
    if (!fasterId) return;
    api<TimeMap>("GET", `/artifacts/${fasterId}/time-map`).then(
      (found) => setTimeMap({ id: fasterId, map: found }),
      (error) => {
        setProblem({ message: messageOf(error) });
        playFaster(false);
      },
    );
  }, [fasterId, playFaster]);
  const fasterMap = timeMap && timeMap.id === fasterId ? timeMap.map : null;

  // Switching versions carries on from the same moment, playing if it was playing.
  const at = useRef({ sec: 0, playing: false });
  const onTime = useCallback((sec: number) => {
    at.current.sec = sec;
    setNow(sec);
  }, []);
  const onPlaying = useCallback((playing: boolean) => {
    at.current.playing = playing;
  }, []);
  const [start, setStart] = useState(at.current);
  function choose(next: Version) {
    if (next !== "faster") {
      setLive(next === "live");
      try {
        localStorage.setItem(LIVE_KEY, next === "live" ? "on" : "off");
      } catch {
        // Storage is blocked: keep the choice for this visit and continue switching.
      }
    }
    if ((next === "faster") === Boolean(faster)) return; // the same player carries on
    setStart({ ...at.current });
    playFaster(next === "faster");
  }

  const onSeek = useCallback((sec: number) => {
    if (fasterMap && !covers(fasterMap, sec)) return notify("That part isn't in the faster video. Play the original to hear it.");
    player.current?.seek(sec);
    // On a phone the player may be a long way up the page.
    document.querySelector(".stage .frame")?.scrollIntoView({ block: "nearest" });
  }, [fasterMap, notify]);

  const show = useCallback((error: unknown, reading?: boolean) =>
    setProblem({ message: messageOf(error), code: error instanceof ApiError ? error.code : undefined, reading }), []);
  /** Run something and show its error above the player. `reading`: it was about reading the talk. */
  const attempt = useCallback(async (action: () => Promise<unknown>, reading?: boolean) => {
    setProblem(null);
    try {
      await action();
    } catch (error) {
      show(error, reading);
    }
  }, [show]);

  const readAgain = () =>
    attempt(async () => {
      const started = await paid((confirmed) =>
        api<Ingest>("POST", `/videos/${video.id}/transcribe`, { model_id: modelId, confirmed_max_micro_usd: confirmed }),
      );
      if (started) {
        setDuplicate(false);
        reload();
      }
    }, true);
  const retryJob = () =>
    attempt(async () => {
      if (!job) return readAgain();
      if (await paid((confirmed) => api<Job>("POST", `/jobs/${job.job_id}/retry`, { confirmed_max_micro_usd: confirmed }))) reload();
    }, true);
  const setLanguage = (native_lang: Lang | null) =>
    attempt(async () => onChange(await api<Video>("PATCH", `/videos/${video.id}`, { native_lang })));

  /** Null goes back to the channel's settings or the defaults. One at a time: leaving the text box by pressing
   *  Reset saves it first, and that must not arrive after the reset. */
  const [saves] = useState(() =>
    saveQueue(async (change: Overrides | null) => onChange(await api<Video>("PATCH", `/videos/${video.id}/overrides`, change))));
  const tune = (change: Overrides | null) => {
    setProblem(null);
    void saves.add(change).then((problem) => problem && show(problem));
  };
  const make = (path: string, body?: unknown) => attempt(() => api("POST", `/videos/${video.id}/pace/${path}`, body).then(reload));
  /** Never with older settings than the page shows: Car Audio goes to the podcast feed, and may be for one part only. */
  const render = async (kind: RenderKind) => {
    const problem = await saves.settle();
    if (problem) show(problem);
    else await make("render", { kind });
  };

  const companion = useCompanion(video, view, modelId, reload, (again, code) =>
    code && NEEDS_KEY.includes(code) ? (
      <Link className="btn" to="/app/settings#keys">Open Settings</Link>
    ) : (
      <button className="btn" onClick={again}>Try again</button>
    ),
  );

  // Until the first reading is done, every tab says the same thing.
  const working = isActive(job);
  let summary: Loadable<Summary> = video.summary ? { state: "ready", data: video.summary } : { state: "loading" };
  let insights: Loadable<Insights> = companion.insights;
  let transcript = companion.transcript;
  if (working) {
    const waiting = { state: "loading", label: connected ? job!.label || "Waiting to start" : "Reconnecting" } as const;
    if (!video.summary) summary = waiting;
    if (!video.insights) insights = waiting;
    if (!video.transcript) transcript = waiting;
  } else if (!video.summary) {
    const message = { state: "message", message: "Lucid hasn't read this video yet." } as const;
    const unwritten = {
      state: "message",
      message: "The transcript is saved, but the key ideas and summary aren't written yet.",
      action: <button className="btn" onClick={companion.loadOverview}>Write them</button>,
    } as const;
    const { overview } = companion;
    summary = !video.transcript ? message : !overview || overview.state === "ready" ? unwritten : overview;
    if (!companion.asked) insights = summary;
    if (!video.transcript) transcript = message;
  }

  const code = job?.status === "failed" ? job.error_code : video.status === "failed" ? video.error_code : null;
  const failure = (job?.status === "failed" && job.error_message) || (video.status === "failed" && video.error_message);
  const site = video.platform === "x" ? "X" : "YouTube";

  return (
    <div className="studio">
      <main className="stage">
        <div className="in">
          {duplicate && (
            <div className="msg" role="status">
              <span className="msg-text">You already have this video. Here is what Lucid wrote last time.</span>
              <button className="btn sm" onClick={readAgain} disabled={working}>Read it again</button>
              <button className="btn sm" onClick={() => setDuplicate(false)}>Close</button>
            </div>
          )}
          {working && job && (
            <div className="msg" role="status">
              <span className="msg-text">{connected ? job.label || "Waiting to start" : "Reconnecting"}</span>
              <span className="num">{job.progress}%</span>
              <button className="btn sm" onClick={() => attempt(() => api("POST", `/jobs/${job.job_id}/cancel`).then(reload))}>
                Stop
              </button>
              <div className="prog" role="progressbar" aria-label="Reading the video" aria-valuenow={job.progress} aria-valuemin={0} aria-valuemax={100}>
                <i style={{ transform: `scaleX(${job.progress / 100})` }} />
              </div>
            </div>
          )}
          {!working && job?.status === "cancelled" && !video.summary && (
            <div className="msg" role="status">
              <span className="msg-text">You stopped this one.</span>
              <button className="btn sm" onClick={retryJob}>Start again</button>
            </div>
          )}
          {!working && failure && (
            <div className="msg" role="alert">
              <span className="msg-text">{failure}</span>
              {code && NEEDS_KEY.includes(code) && <Link className="btn sm" to="/app/settings#keys">Open Settings</Link>}
              {code && (NEEDS_FILE.includes(code) || code === "no_speech") && (
                <button className="btn sm" onClick={() => pickFile(true)}>Upload the file</button>
              )}
              {job && <button className="btn sm" onClick={retryJob}>Try again</button>}
            </div>
          )}
          {problem && (
            <div className="msg" role="alert">
              <span className="msg-text">{problem.message}</span>
              {problem.code && NEEDS_FILE.includes(problem.code) && (
                <button className="btn sm" onClick={() => pickFile(Boolean(problem.reading))}>Upload the file</button>
              )}
            </div>
          )}

          <input
            ref={file}
            type="file"
            accept={UPLOAD_TYPES}
            hidden
            aria-label="Upload the file for this video"
            onChange={(event) => {
              const chosen = event.target.files?.[0];
              if (chosen) uploads.start(chosen, { videoId: video.id, read: toRead.current });
              event.target.value = "";
            }}
          />

          {faster ? (
            fasterMap ? (
              <FilePlayer
                key={faster.id}
                ref={player}
                artifact={{ id: faster.id, kind: "video" }}
                title={`${video.title}, faster`}
                start={start}
                timeMap={fasterMap}
                onTime={onTime}
                onPlaying={onPlaying}
                poster={video.platform === "youtube" ? `https://i.ytimg.com/vi/${video.source_id}/maxresdefault.jpg` : undefined}
              />
            ) : (
              <div className="frame frame-wait" />
            )
          ) : embed ? (
            <YouTubePlayer
              ref={player}
              videoId={video.source_id}
              title={video.title}
              start={start}
              plan={plan}
              onTime={onTime}
              onPlaying={onPlaying}
              onRates={setRates}
              onBlocked={() => setEmbedOff(true)}
            />
          ) : artifact ? (
            <FilePlayer
              key={artifact.id}
              ref={player}
              artifact={artifact}
              title={video.title}
              start={start}
              plan={plan}
              onTime={onTime}
              onPlaying={onPlaying}
            />
          ) : video.platform === "x" ? (
            <PostEmbed postId={video.source_id} />
          ) : (
            <div className="frame frame-off">
              <p>
                {video.platform === "youtube"
                  ? "This video can only be watched on YouTube, so timestamps here don't jump."
                  : "The file for this upload is gone. Upload it again to play it."}
              </p>
            </div>
          )}
          <Credit level={1} title={video.title} by={video.channel} href={video.source_url} site={site} />
          <Strip
            waveform={video.waveform}
            chapters={video.summary?.chapters ?? []}
            duration={video.duration_sec}
            currentSec={now}
            onSeek={canSeek ? onSeek : null}
            skipping={version !== "original" && Boolean(map && longPauses(map).length)}
          />
          {(video.transcript || artifact || (!working && !NOTHING_THERE.includes(code ?? ""))) && (
            <PaceShelf
              {...{ video, renders, surface, rates, version, modules, connected }}
              onVersion={choose}
              onPreset={(id) => tune(PRESETS.find((preset) => preset.id === id)!.pacing)}
              onTune={() => setTuning(true)}
              onAnalyze={() => make("analyze")}
              onRender={render}
              onStop={(render) => attempt(() => api("POST", `/jobs/${render.job_id}/cancel`).then(reload))}
              onUpload={() => pickFile(false)}
            />
          )}
          <PaceDrawer
            video={video}
            surface={surface}
            open={tuning}
            onClose={() => setTuning(false)}
            onSave={tune}
            onReset={() => tune(null)}
          />
          <div className="video-acts">
            <SwitchRow
              label="Indian-language scripts"
              hint="Adds Native and Translit to the transcript. Remembered for this channel."
              checked={video.native_lang !== null}
              onChange={(on) => setLanguage(on ? "ta" : null)}
            />
            {video.native_lang && (
              <Select label="Language in the talk" value={video.native_lang} options={LANGUAGES} onChange={setLanguage} />
            )}
            <button className="btn sm" disabled={working} onClick={() => setDeleting(true)}>Delete video</button>
          </div>
        </div>
      </main>
      <Companion
        view={view}
        onView={setView}
        nativeLang={video.native_lang}
        insights={insights}
        summary={summary}
        comments={companion.comments}
        transcript={transcript}
        onSeek={canSeek ? onSeek : null}
        currentSec={now}
        share={{ title: video.title, url: video.source_url ?? window.location.href }}
        notify={notify}
        tune={(close) => (
          <TuneForm
            ready={Boolean(video.transcript) && !working}
            onRun={(focus) => {
              close();
              setView({ tab: "insights" });
              void companion.loadInsights(view.style, focus, true);
            }}
          />
        )}
        ask={
          video.transcript
            ? async (question) => {
                const answer = await paid((confirmed) =>
                  api<Ask>("POST", `/videos/${video.id}/ask`, { question, model_id: modelId, confirmed_max_micro_usd: confirmed }),
                );
                if (!answer) throw new Error("Not asked. Nothing was spent.");
                return answer;
              }
            : undefined
        }
      />
      <Dialog
        open={deleting}
        onClose={() => setDeleting(false)}
        title="Delete this video?"
        description="Its transcript, insights and any stored file are removed from Lucid. This can't be undone."
      >
        <div className="dialog-acts">
          <button className="btn" onClick={() => setDeleting(false)}>Keep it</button>
          <button
            className="cta"
            onClick={() =>
              attempt(async () => {
                setDeleting(false);
                await api("DELETE", `/videos/${video.id}`);
                navigate("/app");
                notify("Video deleted");
              })
            }
          >
            Delete video
          </button>
        </div>
      </Dialog>
    </div>
  );
}
