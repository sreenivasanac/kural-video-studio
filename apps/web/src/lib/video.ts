import type { Loadable, TranscriptView, View } from "@lucid/companion-ui";
import type { Analysis, Comments, Insights, Job, Lang, Script, ScriptLines, Style, Video } from "@lucid/shared-types";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, messageOf } from "./api";
import { isActive, useJobs } from "./jobs";
import { commentsView, LOADING, ready } from "./loadable";
import { usePaid } from "./paid";

const NONE: Record<string, Job> = {};
const READING_STARTS = 70; // percent: the transcript is saved by then

/** The video, fetched again whenever its job reaches a point where there is more to show. */
export function useVideo(id: string) {
  const [video, setVideo] = useState<Video | null>(null);
  const [error, setError] = useState<{ message: string; missing: boolean } | null>(null);
  const { byVideo, renders, resynced } = useJobs();
  const live = byVideo[id];
  const newest = live ?? video?.job;
  const making = Object.values(renders[id] ?? NONE);
  const stage = [
    live ? `${live.job_id}:${live.status}:${live.progress >= READING_STARTS}` : "",
    ...making.map((job) => `${job.job_id}:${job.status}`),
  ].join();

  const latest = useRef(0); // a slow answer must not replace a newer one, or another video's
  const reload = useCallback(() => {
    const asked = ++latest.current;
    return api<Video>("GET", `/videos/${id}`).then(
      (found) => {
        if (asked !== latest.current) return;
        setVideo(found);
        setError(null);
      },
      (problem) => {
        if (asked !== latest.current) return;
        setError({ message: messageOf(problem), missing: problem instanceof ApiError && problem.status === 404 });
      },
    );
  }, [id]);
  useEffect(() => void reload(), [reload, stage, resynced]);
  const saved = (video?.render_jobs ?? []).filter((job) => !renders[id]?.[job.kind]);
  return { video: video?.id === id ? video : null, error, reload, setVideo, job: newest ?? null, renders: [...saved, ...making] };
}

type Result<T> = { data: T } | { error: string; code?: string } | { pending: true } | { declined: true };

/** Everything in the companion that is written on demand: other insight styles, scripts, comments. */
export function useCompanion(video: Video, view: View, modelId: string | null, reload: () => Promise<void>, retry: (again: () => void, code?: string) => React.ReactNode) {
  const paid = usePaid();
  const [made, setMade] = useState<Record<string, Result<unknown>>>({});
  const version = `${video.id}:${video.transcript?.engine}:${video.job?.job_id}:${video.native_lang}`;
  const versionNow = useRef(version);
  useEffect(() => {
    versionNow.current = version;
    setMade({}); // a new transcript or language makes all of it stale
  }, [version]);

  const run = useCallback(
    async (key: string, request: (confirmed?: number) => Promise<unknown>) => {
      const started = versionNow.current;
      const put = (result: Result<unknown>) =>
        versionNow.current === started && setMade((all) => ({ ...all, [key]: result }));
      put({ pending: true });
      try {
        const data = await paid(request);
        put(data === null ? { declined: true } : { data });
      } catch (error) {
        put({ error: messageOf(error), code: error instanceof ApiError ? error.code : undefined });
      }
    },
    [paid],
  );

  const post = `/videos/${video.id}`;
  const loadInsights = useCallback(
    (style: Style, focus = "", regenerate = false) =>
      run(`insights:${style}`, async (confirmed) => {
        const reply = await api<Analysis>("POST", `${post}/analyze`, {
          kind: "insights", style, focus, regenerate, model_id: modelId, confirmed_max_micro_usd: confirmed,
        });
        return reply.insights;
      }),
    [run, post, modelId],
  );
  /** The key ideas and the summary come from one paid answer. */
  const loadOverview = useCallback(
    () =>
      run("overview", async (confirmed) => {
        await api<Analysis>("POST", `${post}/analyze`, {
          kind: "summary", model_id: modelId, confirmed_max_micro_usd: confirmed,
        });
        await reload();
        return true;
      }),
    [run, post, modelId, reload],
  );
  const loadScript = useCallback(
    (script: Script) =>
      run(`script:${script}`, async (confirmed) => {
        const reply = await api<ScriptLines>("POST", `${post}/transcript/script`, {
          script, model_id: modelId, confirmed_max_micro_usd: confirmed,
        });
        return reply.lines;
      }),
    [run, post, modelId],
  );
  const loadComments = useCallback(async () => {
    await run("comments", () => api<Comments>("GET", `${post}/comments`));
  }, [run, post]);
  const loadCommentsTldr = useCallback(
    () =>
      run("tldr", async (confirmed) => {
        const reply = await api<Analysis>("POST", `${post}/analyze`, {
          kind: "comments", model_id: modelId, confirmed_max_micro_usd: confirmed,
        });
        return reply.comments?.tldr ?? null;
      }),
    [run, post, modelId],
  );

  const saved = video.transcript;
  const style = view.style;
  const script: Script = video.native_lang ? view.script : "codemix";
  const insightsHere = made[`insights:${style}`];
  const scriptHere = made[`script:${script}`];
  const commentsHere = made.comments as Result<Comments> | undefined;
  const hasInsights = Boolean(insightsHere) || (style === "insightful" && video.insights);
  const idle = !isActive(video.job);

  // Fetch what the open tab needs, once. Not the insights of a talk that was never summed up (a failed or
  // stopped reading): opening a page must not start the paid step that didn't finish.
  const needsInsights = view.tab === "insights" && !hasInsights && saved && video.summary && idle;
  const needsScript = view.tab === "transcript" && saved && !saved.scripts[script] && !scriptHere;
  const needsComments = view.tab === "comments" && !commentsHere;
  const comments = commentsHere && "data" in commentsHere ? commentsHere.data : null;
  const needsTldr = view.tab === "comments" && comments?.status === "ok" && !comments.tldr && !made.tldr && saved;
  useEffect(() => void (needsInsights && loadInsights(style)), [needsInsights, loadInsights, style]);
  useEffect(() => void (needsScript && loadScript(script)), [needsScript, loadScript, script]);
  useEffect(() => void (needsComments && loadComments()), [needsComments, loadComments]);
  useEffect(() => void (needsTldr && loadCommentsTldr()), [needsTldr, loadCommentsTldr]);

  function show<T>(result: Result<T> | undefined, again: () => void): Loadable<T> {
    if (!result || "pending" in result) return LOADING;
    if ("data" in result) return ready(result.data);
    if ("declined" in result) return { state: "message", message: "Not written yet.", action: retry(again) };
    return { state: "message", message: result.error, action: retry(again, result.code) };
  }

  const insights = insightsHere
    ? show(insightsHere as Result<Insights>, () => loadInsights(style))
    : style === "insightful" && video.insights
      ? ready(video.insights)
      : LOADING;

  let transcript: Loadable<TranscriptView> = LOADING;
  if (saved) {
    const lines = saved.scripts[script];
    const note = saved.timestamps_approx ? "Times are approximate for this talk." : undefined;
    const from = lines ? ready(lines) : show(scriptHere as Result<string[]>, () => loadScript(script));
    transcript = from.state === "ready" ? ready({ segments: saved.segments, lines: from.data, note }) : from;
  }

  let commentsShown: Loadable<Comments> = show(commentsHere, loadComments);
  if (comments) {
    const tldr = made.tldr && "data" in made.tldr ? (made.tldr.data as string | null) : comments.tldr;
    commentsShown = commentsView({ ...comments, tldr });
  }
  const overview = made.overview && show(made.overview, loadOverview);
  return { insights, transcript, comments: commentsShown, loadInsights, loadOverview, overview, asked: Boolean(insightsHere) };
}

export const LANGUAGES: { value: Lang; label: string }[] = [
  { value: "ta", label: "Tamil" },
  { value: "hi", label: "Hindi" },
  { value: "sa", label: "Sanskrit" },
];
