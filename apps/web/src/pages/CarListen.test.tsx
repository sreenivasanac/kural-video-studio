import type { CarEpisode } from "@lucid/shared-types";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";
import { ToastProvider } from "../lib/toast";
import CarListen from "./CarListen";

const episode: CarEpisode = {
  id: "ep-1",
  video_id: "v-1",
  title: "Blocked storage talk",
  speaker: "Speaker",
  native_lang: null,
  duration_ms: 60_000,
  size_bytes: 1024,
  pinned: true,
  chapters: [{ title: "Intro", start: 0 }],
  lines: [{ start: 0, text: "Hello from the car." }],
};

vi.mock("../lib/api", () => ({
  api: vi.fn(async (_method: string, path: string) =>
    path === "/car/episodes" ? [episode] : { available: false, reason: "no vault", feed_url: null, episode_count: 0, rotated_at: null },
  ),
  ApiError: class ApiError extends Error {
    code = "err";
    status = 500;
  },
  messageOf: () => "error",
}));

vi.mock("../lib/offline-audio", () => ({
  canSave: () => false,
  offlineEpisodes: async () => [],
  rememberSeen: async () => {},
  removeEpisode: async () => {},
  savedEpisodes: async () => [],
  saveEpisode: async () => {},
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

test("Car Listen renders from position 0 when site storage is blocked", async () => {
  const blocked = new DOMException("blocked", "SecurityError");
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw blocked; });
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw blocked; });
  vi.spyOn(Storage.prototype, "removeItem").mockImplementation(() => { throw blocked; });

  render(
    <MemoryRouter>
      <ToastProvider>
        <CarListen />
      </ToastProvider>
    </MemoryRouter>,
  );

  await screen.findByRole("heading", { name: "Blocked storage talk" });
  expect(screen.getByText("Hello from the car.")).toBeTruthy();
});
