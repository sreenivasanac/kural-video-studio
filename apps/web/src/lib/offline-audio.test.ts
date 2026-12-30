import type { CarEpisode } from "@lucid/shared-types";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { saveEpisode } from "./offline-audio";

const register = vi.fn();
const fetched = vi.fn();
/** What public/sw.js answers when it is asked for a complete copy of the app. Null: it never does. */
let answer: boolean | null;

beforeEach(() => {
  vi.stubEnv("PROD", true);
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
  register.mockReset().mockResolvedValue({});
  fetched.mockReset().mockResolvedValue(new Response(null, { status: 404 }));
  const active = { postMessage: (_: string, [port]: MessagePort[]) => answer !== null && port!.postMessage(answer) };
  // A copy that some earlier worker finished proves nothing about now.
  vi.stubGlobal("caches", { keys: async () => ["lucid-shell-one", "lucid-shell-one-ready"] });
  vi.stubGlobal("indexedDB", {});
  vi.stubGlobal("navigator", { serviceWorker: { register, ready: Promise.resolve({ active }) } });
  vi.stubGlobal("fetch", fetched);
});
afterEach(() => (vi.useRealTimers(), vi.unstubAllGlobals(), vi.unstubAllEnvs()));

const save = () => saveEpisode({ id: "a" } as CarEpisode, () => {});

test.each([
  ["the worker can't be registered", () => register.mockRejectedValue(new TypeError("blocked")), true],
  ["the worker couldn't copy the app", () => {}, false],
  ["the worker never answers", () => {}, null],
])("an episode isn't called saved when %s", async (_, arrange, says) => {
  arrange();
  answer = says;
  const saving = expect(save()).rejects.toThrow("couldn't save its own page");
  await vi.advanceTimersByTimeAsync(31_000);
  await saving;
  expect(register).toHaveBeenCalledWith("/sw.js");
  expect(fetched).not.toHaveBeenCalled();
});

test("the sound is fetched once the worker has the whole app", async () => {
  answer = true;
  await expect(save()).rejects.toThrow("file is gone"); // the 404 above
  expect(fetched).toHaveBeenCalledWith("/api/artifacts/a/stream");
});
