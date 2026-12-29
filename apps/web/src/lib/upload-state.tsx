import type { Engine, Ingest, Upload } from "@lucid/shared-types";
import { createContext, use, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError, messageOf } from "./api";
import { useModels } from "./models";
import { usePaid } from "./paid";
import { discardUpload, forgetUpload, sameFile, sendFile, unfinished, type Unfinished } from "./uploads";

export type UploadState =
  | { phase: "idle" }
  | { phase: "sending"; name: string; size: number; sent: number }
  | { phase: "finishing"; name: string }
  /** Stopped part-way: by a reload, a lost connection or the Stop button. */
  | { phase: "paused"; saved: Unfinished; sent: number; problem?: string }
  | { phase: "failed"; name: string; problem: string };

type Uploads = {
  state: UploadState;
  /** `videoId` attaches the file to a video Lucid couldn't fetch by itself. */
  start: (file: File, videoId?: string) => void;
  resume: (file: File) => void;
  finish: () => void;
  stop: () => void;
  discard: () => void;
};
const Context = createContext<Uploads | null>(null);

export function UploadProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<UploadState>({ phase: "idle" });
  const running = useRef<AbortController | null>(null);
  const navigate = useNavigate();
  const paid = usePaid();
  const { modelFor, engine: picked } = useModels();

  // After a reload, ask the server how much of the last upload it has.
  useEffect(() => {
    const saved = unfinished();
    if (!saved) return;
    api<Upload>("GET", `/uploads/${saved.id}`).then(
      (upload) => {
        if (upload.status === "complete") return forgetUpload();
        // An upload started meanwhile wins.
        setState((now) => (now.phase === "idle" ? { phase: "paused", saved, sent: upload.received_bytes } : now));
      },
      (error) => {
        if (error instanceof ApiError && error.status === 404) forgetUpload();
      },
    );
  }, []);

  const complete = useCallback(async (id: string, name: string, size: number, engine?: Engine) => {
    setState({ phase: "finishing", name });
    const done = await paid((confirmed) =>
      api<Ingest>("POST", `/uploads/${id}/complete`, { model_id: modelFor(), engine, confirmed_max_micro_usd: confirmed }),
    );
    const saved = unfinished();
    if (!done) return setState(saved ? { phase: "paused", saved, sent: size } : { phase: "idle" });
    forgetUpload();
    setState({ phase: "idle" });
    navigate(`/app/v/${done.video_id}`);
  }, [modelFor, navigate, paid]);

  const start = useCallback(async (file: File, videoId?: string, engine: Engine = picked) => {
    // Checked before anything is sent: a file can't be read this way, however long it uploads.
    if (engine === "captions")
      return setState({ phase: "failed", name: file.name, problem: "Only YouTube videos have captions. Pick another source in the model menu, then choose the file again." });
    running.current?.abort();
    const abort = new AbortController();
    running.current = abort;
    let sent = 0;
    setState({ phase: "sending", name: file.name, size: file.size, sent });
    try {
      const id = await sendFile(file, {
        videoId,
        engine,
        signal: abort.signal,
        onProgress: (bytes) => {
          sent = bytes;
          setState({ phase: "sending", name: file.name, size: file.size, sent });
        },
      });
      await complete(id, file.name, file.size, engine);
    } catch (error) {
      if (running.current !== abort) return; // another upload took over
      const problem = (error as Error).name === "AbortError" ? undefined : messageOf(error);
      const saved = unfinished();
      const resumable = !(error instanceof ApiError) || error.status === 0 || error.status >= 500 || error.status === 424;
      if (saved && resumable) setState({ phase: "paused", saved, sent, problem });
      else {
        // The file itself was refused, so keeping it around helps nobody.
        if (saved) void discardUpload(saved.id);
        setState({ phase: "failed", name: file.name, problem: problem ?? "The upload stopped." });
      }
    }
  }, [complete, picked]);

  const value = useMemo<Uploads>(() => ({
    state,
    start: (file, videoId) => void start(file, videoId),
    resume(file) {
      if (state.phase !== "paused") return;
      if (sameFile(state.saved, file)) void start(file, state.saved.videoId, state.saved.engine);
      else setState({ ...state, problem: `That is a different file. Choose ${state.saved.name} to carry on.` });
    },
    finish() {
      if (state.phase !== "paused") return;
      const paused = state;
      complete(paused.saved.id, paused.saved.name, paused.saved.size, paused.saved.engine).catch((error) =>
        setState({ ...paused, problem: messageOf(error) }),
      );
    },
    stop: () => running.current?.abort(),
    discard() {
      if (state.phase === "paused") void discardUpload(state.saved.id);
      setState({ phase: "idle" });
    },
  }), [state, start, complete]);
  return <Context value={value}>{children}</Context>;
}

export function useUploads() {
  const value = use(Context);
  if (!value) throw new Error("useUploads needs UploadProvider");
  return value;
}
