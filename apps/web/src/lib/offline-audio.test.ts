import type { CarEpisode } from "@lucid/shared-types";
import { expect, test, vi } from "vitest";
import { saveEpisode } from "./offline-audio";

test("an episode isn't called saved while the page that plays it couldn't be", async () => {
  vi.stubEnv("PROD", true);
  vi.useFakeTimers();
  const register = vi.fn(async () => ({}));
  vi.stubGlobal("caches", { keys: async () => ["lucid-shell-one"] }); // begun, never finished
  vi.stubGlobal("indexedDB", {});
  vi.stubGlobal("navigator", { serviceWorker: { register, ready: new Promise(() => {}) } });
  const fetched = vi.fn();
  vi.stubGlobal("fetch", fetched);
  const saving = expect(saveEpisode({ id: "a" } as CarEpisode, () => {})).rejects.toThrow("couldn't save its own page");
  await vi.advanceTimersByTimeAsync(31_000);
  await saving;
  expect(register).toHaveBeenCalledWith("/sw.js"); // and it did try again
  expect(fetched).not.toHaveBeenCalled();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});
