import type { CarEpisode } from "@lucid/shared-types";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { keepFor, saveEpisode, wipeOffline } from "./offline-audio";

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
  expect(fetched).toHaveBeenCalledWith("/api/artifacts/a/stream", { signal: expect.any(AbortSignal) });
});

const deleting = (happens: "onsuccess" | "onerror") => () => {
  const request: Record<string, unknown> = { error: new Error("disk") };
  queueMicrotask(() => (request[happens] as () => void)());
  return request;
};

test("emptying the device stops a save under way", async () => {
  answer = true;
  vi.stubGlobal("caches", { delete: async () => true });
  vi.stubGlobal("indexedDB", { deleteDatabase: deleting("onsuccess") });
  fetched.mockImplementation((_, { signal }: { signal: AbortSignal }) => new Promise((_, stop) => signal.addEventListener("abort", () => stop(signal.reason))));
  const stopped = expect(save()).rejects.toThrow("Try saving it again");
  await vi.waitFor(() => expect(fetched).toHaveBeenCalled());
  await wipeOffline();
  await stopped;
});

test("a device that couldn't be emptied is still the last person's, so the next sign-in tries again", async () => {
  vi.stubGlobal("caches", { delete: async () => true });
  vi.stubGlobal("indexedDB", { deleteDatabase: deleting("onerror") });
  localStorage.setItem("lucid-offline-owner", "first");
  await expect(keepFor("second")).rejects.toThrow("disk");
  expect(localStorage.getItem("lucid-offline-owner")).toBe("first");
  vi.stubGlobal("indexedDB", { deleteDatabase: deleting("onsuccess") });
  await keepFor("second");
  expect(localStorage.getItem("lucid-offline-owner")).toBe("second");
});

test("private browsing with blocked site storage still opens the app", async () => {
  const blocked = new DOMException("blocked", "SecurityError");
  const getItem = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw blocked; });
  vi.stubGlobal("caches", { delete: vi.fn().mockRejectedValue(blocked) });
  await expect(keepFor("first")).resolves.toBeUndefined();
  getItem.mockRestore();
});
