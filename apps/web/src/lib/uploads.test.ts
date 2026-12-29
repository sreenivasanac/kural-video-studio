import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { sendFile, unfinished } from "./uploads";

const CHUNK = 4;
const file = () => new File(["0123456789"], "talk.mp4", { lastModified: 7 }); // three pieces: 4, 4, 2

/** A small stand-in for the upload API that remembers which pieces it has. */
function server() {
  const pieces = new Map<number, number>();
  const calls: string[] = [];
  let fail: (n: number) => number | "offline" | null = () => null;
  const state = () => ({
    upload_id: "up1", chunk_size_bytes: CHUNK, status: "open",
    received_chunks: [...pieces.keys()], received_bytes: [...pieces.values()].reduce((a, b) => a + b, 0),
  });
  const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    calls.push(`${init.method} ${url}`);
    if (url.endsWith("/init")) return json(201, state());
    const n = /chunk\/(\d+)$/.exec(url)?.[1];
    if (n === undefined) return json(200, state());
    const problem = fail(Number(n));
    if (problem === "offline") throw new TypeError("Failed to fetch");
    if (problem) return json(problem, { detail: { code: "x", message: "No" } });
    pieces.set(Number(n), (init.body as Blob).size);
    return json(200, state());
  });
  return { calls, pieces, failWith: (rule: typeof fail) => (fail = rule) };
}

beforeEach(() => {
  localStorage.clear();
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function send(options: { videoId?: string; signal?: AbortSignal } = {}) {
  const progress: number[] = [];
  const done = sendFile(file(), {
    signal: new AbortController().signal, ...options, onProgress: (sent) => progress.push(sent),
  }).then((id) => ({ id }), (error: Error) => ({ error }));
  await vi.runAllTimersAsync();
  return { progress, ...(await done) };
}

test("sends every piece once and reports real progress", async () => {
  const api = server();
  const result = await send();
  expect(result).toMatchObject({ id: "up1", progress: [0, 4, 8, 10] });
  expect([...api.pieces]).toEqual([[0, 4], [1, 4], [2, 2]]);
});

test("the same file picked again sends only what the server is missing", async () => {
  const api = server();
  api.failWith((n) => (n === 1 ? 400 : null));
  expect(await send()).toHaveProperty("error");
  expect(unfinished()).toMatchObject({ id: "up1", name: "talk.mp4" });
  api.failWith(() => null);
  api.calls.length = 0;
  const again = await send();
  expect(again).toMatchObject({ id: "up1", progress: [4, 8, 10] });
  expect(api.calls).toEqual([
    "GET /api/uploads/up1", "PUT /api/uploads/up1/chunk/1", "PUT /api/uploads/up1/chunk/2",
  ]);
});

test("a file meant for another video is a new upload", async () => {
  const api = server();
  await send();
  api.calls.length = 0;
  await send({ videoId: "v2" });
  expect(api.calls[0]).toBe("POST /api/uploads/init");
});

test("a dropped connection is retried, a refusal is not", async () => {
  const api = server();
  let drops = 2;
  api.failWith((n) => (n === 1 && drops-- > 0 ? "offline" : null));
  expect(await send()).toMatchObject({ id: "up1" });
  expect(api.calls.filter((call) => call.endsWith("chunk/1"))).toHaveLength(3);

  localStorage.clear();
  const strict = server();
  strict.failWith((n) => (n === 0 ? 413 : null));
  expect(await send()).toHaveProperty("error");
  expect(strict.calls.filter((call) => call.endsWith("chunk/0"))).toHaveLength(1);
});
