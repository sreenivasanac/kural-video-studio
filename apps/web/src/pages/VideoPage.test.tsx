import type { Video } from "@lucid/shared-types";
import { TipProvider } from "@lucid/companion-ui";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";
import { ToastProvider } from "../lib/toast";
import VideoPage from "./VideoPage";

const video: Video = {
  id: "v-1",
  platform: "upload",
  source_id: "src-1",
  source_url: null,
  title: "Storage blocked studio",
  channel: "Channel",
  duration_sec: 60,
  status: "ready",
  embeddable: true,
  native_lang: null,
  indic_mode: false,
  indic_override: false,
  based_on: "your default pacing",
  error_code: null,
  error_message: null,
  model_id: null,
  artifact: { id: "a-1", kind: "video", mime_type: "video/mp4", duration_ms: 60_000 },
  paced_mp4: null,
  car_m4a: null,
  silence_map: { source: "vad", music_analyzed: true, min_pause_sec: 0.15, pauses: [[5000, 9000]], protected: [] },
  waveform: null,
  overrides: {},
  effective_pacing: { pause_threshold_sec: 0.3, kept_breath_sec: 0.15, speech_speed: 1.25, silence_speed: 2.5, keep_music: true, chapter_start_sec: null, chapter_end_sec: null },
  summary: { tldr: "Summary", summary: [], chapters: [] },
  insights: null,
  transcript: { engine: "sarvam", language_code: null, timestamps_approx: false, segments: [{ start: 0, end: 60 }], scripts: { codemix: ["Line"] } },
  job: null,
  render_jobs: [],
  created_at: 0,
};

vi.mock("../lib/video", () => ({
  LANGUAGES: [{ value: "ta", label: "Tamil" }],
  useVideo: () => ({
    video,
    error: null,
    reload: async () => {},
    setVideo: () => {},
    job: null,
    renders: [],
  }),
  useCompanion: () => ({
    insights: { state: "message", message: "None" },
    comments: { state: "message", message: "None" },
    transcript: { state: "message", message: "None" },
    overview: null,
    asked: false,
    loadOverview: () => {},
    loadInsights: async () => {},
  }),
}));

vi.mock("../lib/jobs", () => ({ isActive: () => false, useJobs: () => ({ connected: true }) }));
vi.mock("../lib/models", () => ({ useModels: () => ({ modelFor: () => "gemini:gemini-3.5-flash-lite" }) }));
vi.mock("../lib/modules", () => ({ useModules: () => ({ pace: true, files: true, car: true }) }));
vi.mock("../lib/paid", () => ({ usePaid: () => async (run: (n: number | null) => Promise<unknown>) => run(null) }));
vi.mock("../lib/upload-state", () => ({ useUploads: () => ({ start: () => {} }) }));
vi.mock("../lib/view", () => ({ useView: () => [{ tab: "summary", style: "insightful", group: "list", script: "codemix" }, () => {}] }));
vi.mock("../lib/api", () => ({
  api: vi.fn(async () => ({})),
  ApiError: class ApiError extends Error {
    code = "err";
    status = 500;
  },
  messageOf: () => "error",
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

test("VideoPage renders and switches pacing versions when site storage is blocked", async () => {
  const blocked = new DOMException("blocked", "SecurityError");
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw blocked; });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw blocked; });

  render(
    <MemoryRouter initialEntries={["/app/v/v-1"]}>
      <ToastProvider>
        <TipProvider>
          <Routes>
            <Route path="/app/v/:id" element={<VideoPage />} />
          </Routes>
        </TipProvider>
      </ToastProvider>
    </MemoryRouter>,
  );

  await screen.findByRole("heading", { name: "Storage blocked studio" });
  await userEvent.click(screen.getByRole("radio", { name: /Original/ }));
  expect(screen.getByRole("heading", { name: "Storage blocked studio" })).toBeTruthy();
});
