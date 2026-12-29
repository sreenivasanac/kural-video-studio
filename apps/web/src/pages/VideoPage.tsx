import { Companion, Dialog, Select, SwitchRow, type Loadable } from "@lucid/companion-ui";
import type { Ask, Ingest, Insights, Job, Lang, Summary, Video } from "@lucid/shared-types";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Credit } from "../components/Credit";
import { PaceDeck, PaceShelf, type Playing } from "../components/PaceDeck";
import { PaceDrawer } from "../components/PaceDrawer";
import { Strip } from "../components/Strip";
import { TuneForm } from "../components/TuneForm";
import { UPLOAD_TYPES } from "../config";
import { api, ApiError, messageOf } from "../lib/api";
import { isActive, useJobs } from "../lib/jobs";
import { useModels } from "../lib/models";
import { hasPace, longPauses, PRESETS, type Pacing, type Surface } from "../lib/pace";
import { usePaid } from "../lib/paid";
import { FilePlayer, PostEmbed, YouTubePlayer, type PlayerHandle } from "../lib/player";
import { useToast } from "../lib/toast";
import { useUploads } from "../lib/upload-state";
import { LANGUAGES, useCompanion, useVideo } from "../lib/video";
import { useView } from "../lib/view";

type Look = { pace?: "deck" | "shelf"; tuning?: boolean };

export default function VideoPage(look: Look) {
  const id = useParams().id!;
  const { video, error, reload, setVideo, job } = useVideo(id);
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
  return <Studio key={id} video={{ ...video, job }} onChange={setVideo} reload={reload} {...look} />;
}

/** Can't be fixed by trying again, only by giving Lucid the file. */
const NEEDS_FILE = ["blocked", "private", "deleted", "age_restricted", "region_blocked", "not_a_video", "fetch_failed", "no_captions", "needs_upload", "unlisted"];
const NEEDS_KEY = ["missing_key", "key_rejected", "quota"];

function Studio({ video, onChange, reload, pace = "deck", tuning: tuningAtFirst = false }: Look & {
  video: Video;
  onChange: (video: Video) => void;
  reload: () => Promise<void>;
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
  const [now, setNow] = useState(0);
  const [embedOff, setEmbedOff] = useState(!video.embeddable);
  const location = useLocation();
  const [duplicate, setDuplicate] = useState(Boolean(location.state?.duplicate));
  const [deleting, setDeleting] = useState(false);
  const [problem, setProblem] = useState<{ message: string; code?: string } | null>(null);

  useEffect(() => {
    document.title = `${video.title}, Lucid`;
  }, [video.title]);
  // Adding a video twice lands on this same page, so the notice follows the latest visit.
  useEffect(() => setDuplicate(Boolean(location.state?.duplicate)), [location.key, location.state]);

  // Which version plays is in the address, so a reload or a shared link keeps it.
  const [params, setParams] = useSearchParams();
  const paced = hasPace(video) ? video : null;
  const playing: Playing = params.get("play") === "faster" && paced?.paced_mp4 ? "faster" : "original";
  const [live, setLive] = useState(true);
  const [tuning, setTuning] = useState(tuningAtFirst);
  const Pace = pace === "shelf" ? PaceShelf : PaceDeck;

  const showEmbed = video.platform === "youtube" && !embedOff && playing === "original";
  const surface: Surface = showEmbed ? "youtube" : artifact || playing === "faster" ? "file" : "post";
  const canSeek = showEmbed || artifact !== null || playing === "faster";
  const onSeek = useCallback((sec: number) => {
    player.current?.seek(sec);
    // On a phone the player may be a long way up the page.
    document.querySelector(".stage .frame")?.scrollIntoView({ block: "nearest" });
  }, []);

  /** Run something and show its error above the player. */
  const attempt = useCallback(async (action: () => Promise<unknown>) => {
    setProblem(null);
    try {
      await action();
    } catch (error) {
      setProblem({ message: messageOf(error), code: error instanceof ApiError ? error.code : undefined });
    }
  }, []);

  const readAgain = () =>
    attempt(async () => {
      const started = await paid((confirmed) =>
        api<Ingest>("POST", `/videos/${video.id}/transcribe`, { model_id: modelId, confirmed_max_micro_usd: confirmed }),
      );
      if (started) {
        setDuplicate(false);
        reload();
      }
    });
  const retryJob = () =>
    attempt(async () => {
      if (!job) return readAgain();
      if (await paid((confirmed) => api<Job>("POST", `/jobs/${job.job_id}/retry`, { confirmed_max_micro_usd: confirmed }))) reload();
    });
  const setLanguage = (native_lang: Lang | null) =>
    attempt(async () => onChange(await api<Video>("PATCH", `/videos/${video.id}`, { native_lang })));

  const tune = (change: Partial<Pacing> & { focus?: string }) =>
    attempt(async () => onChange(await api<Video>("PATCH", `/videos/${video.id}/overrides`, change)));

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
                <button className="btn sm" onClick={() => file.current!.click()}>Upload the file</button>
              )}
              {job && <button className="btn sm" onClick={retryJob}>Try again</button>}
            </div>
          )}
          {problem && (
            <div className="msg" role="alert">
              <span className="msg-text">{problem.message}</span>
              {problem.code && NEEDS_FILE.includes(problem.code) && (
                <button className="btn sm" onClick={() => file.current!.click()}>Upload the file</button>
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
              if (chosen) uploads.start(chosen, video.id);
              event.target.value = "";
            }}
          />

          {showEmbed ? (
            <YouTubePlayer ref={player} videoId={video.source_id} title={video.title} onTime={setNow} onBlocked={() => setEmbedOff(true)} />
          ) : playing === "faster" ? (
            <FilePlayer
              ref={player}
              artifact={{ kind: "video", ...paced!.paced_mp4! }}
              title={`${video.title}, faster`}
              onTime={setNow}
              poster={video.platform === "youtube" ? `https://i.ytimg.com/vi/${video.source_id}/maxresdefault.jpg` : undefined}
            />
          ) : artifact ? (
            <FilePlayer ref={player} artifact={artifact} title={video.title} onTime={setNow} />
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
            skipping={live && surface !== "post" && Boolean(paced?.silence_map && longPauses(paced.silence_map).length)}
          />
          {paced && (
            <>
              <Pace
                video={paced}
                surface={surface}
                live={live}
                playing={playing}
                connected={connected}
                onLive={setLive}
                onPlay={(version) =>
                  setParams((now) => {
                    const next = new URLSearchParams(now);
                    if (version === "faster") next.set("play", version);
                    else next.delete("play");
                    return next;
                  }, { replace: true, preventScrollReset: true })
                }
                onPreset={(id) => tune(PRESETS.find((preset) => preset.id === id)!.pacing)}
                onTune={() => setTuning(true)}
                onAnalyze={() => attempt(() => api("POST", `/videos/${video.id}/pace/analyze`).then(reload))}
                onRender={(kind) => attempt(() => api("POST", `/videos/${video.id}/pace/render`, { kind }).then(reload))}
                onStop={(render) => attempt(() => api("POST", `/jobs/${render.job_id}/cancel`).then(reload))}
                onUpload={() => file.current!.click()}
              />
              <PaceDrawer
                video={paced}
                surface={surface}
                open={tuning}
                onClose={() => setTuning(false)}
                onSave={tune}
                onReset={() => attempt(async () => onChange(await api<Video>("PATCH", `/videos/${video.id}/overrides`, null)))}
              />
            </>
          )}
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
