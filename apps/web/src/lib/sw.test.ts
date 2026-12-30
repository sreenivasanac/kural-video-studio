// @vitest-environment node
import fc from "fast-check";
import { readFileSync } from "node:fs";
import { beforeEach, expect, test, vi } from "vitest";

/* The real public/sw.js, run with just enough of a browser around it. */
const ORIGIN = "https://lucid.example";
const BYTES = Uint8Array.from({ length: 1000 }, (_, i) => i % 251);
type Handler = (event: Record<string, unknown>) => void;

/** Cache Storage, kept in memory. */
class Caches {
  all = new Map<string, Map<string, Response>>();
  constructor(readonly network: typeof fetch) {}
  key = (request: string | Request) => new URL(typeof request === "string" ? request : request.url, ORIGIN).pathname;
  open = async (name: string) => {
    const files = this.all.get(name) ?? new Map<string, Response>();
    this.all.set(name, files);
    return {
      match: async (request: string | Request) => files.get(this.key(request))?.clone(),
      put: async (request: string, reply: Response) => void files.set(this.key(request), reply),
      addAll: async (list: string[]) => {
        for (const file of list) files.set(file, await this.network(new URL(file, ORIGIN)));
      },
    };
  };
  has = async (name: string) => this.all.has(name);
  keys = async () => [...this.all.keys()];
  delete = async (name: string) => this.all.delete(name);
  match = async (request: string | Request) => [...this.all.values()].map((files) => files.get(this.key(request))).find(Boolean)?.clone();
}

let network: ReturnType<typeof vi.fn<typeof fetch>>;
let caches: Caches;
let on: Record<string, Handler>;
let build = { version: "one", files: ["/index.html", "/assets/car-1.js"] };

beforeEach(() => {
  build = { version: "one", files: ["/index.html", "/assets/car-1.js"] };
  network = vi.fn(async (input) => {
    const { pathname } = new URL(typeof input === "object" && "url" in input ? input.url : String(input), ORIGIN);
    return pathname === "/sw-manifest.json" ? Response.json(build) : new Response(`online ${pathname}`);
  });
  caches = new Caches(network);
  on = {};
  const self = { location: { origin: ORIGIN }, addEventListener: (name: string, handler: Handler) => (on[name] = handler), skipWaiting: () => {}, clients: { claim: () => {} } };
  new Function("self", "caches", "fetch", readFileSync("public/sw.js", "utf8"))(self, caches, network);
});

const wait = (name: string, event = {}) => new Promise<void>((resolve, reject) => on[name]!({ ports: [], ...event, waitUntil: (work: Promise<void>) => work.then(resolve, reject) }));
/** The worker's answer, or null when it leaves the request to the browser. */
function ask(path: string, { mode, method = "GET", range }: { mode?: string; method?: string; range?: string } = {}) {
  let answer: Promise<Response> | null = null;
  const url = new URL(path, ORIGIN).href;
  const request = { url, method, mode, headers: new Headers(range ? { Range: range } : {}) };
  on.fetch!({ request, respondWith: (reply: Promise<Response>) => (answer = reply) });
  return answer as Promise<Response> | null;
}
const offline = () => network.mockRejectedValue(new TypeError("no connection"));
const save = async () => (await caches.open("lucid-car-audio-v1")).put("/api/artifacts/a1/stream", new Response(BYTES, { headers: { "Content-Type": "audio/mp4" } }));
const bytes = async (reply: Response) => [...new Uint8Array(await reply.arrayBuffer())];

test("a saved episode answers with exactly the bytes a player asks for", async () => {
  await save();
  offline();
  const part = (await ask("/api/artifacts/a1/stream", { range: "bytes=100-199" }))!;
  expect([part.status, part.headers.get("Content-Range"), part.headers.get("Content-Length"), part.headers.get("Content-Type")]).toEqual([206, "bytes 100-199/1000", "100", "audio/mp4"]);
  expect(await bytes(part)).toEqual([...BYTES.slice(100, 200)]);
  const last = (await ask("/api/artifacts/a1/stream", { range: "bytes=-10" }))!;
  expect([last.status, last.headers.get("Content-Range")]).toEqual([206, "bytes 990-999/1000"]);
  const past = (await ask("/api/artifacts/a1/stream", { range: "bytes=1000-" }))!;
  expect([past.status, past.headers.get("Content-Range")]).toEqual([416, "bytes */1000"]);
  const whole = (await ask("/api/artifacts/a1/stream"))!;
  expect([whole.status, (await bytes(whole)).length]).toEqual([200, 1000]);
});

test("any range that starts inside the file gives those bytes and says so", async () => {
  await save();
  await fc.assert(fc.asyncProperty(fc.nat(999), fc.nat(3000), async (start, more) => {
    const reply = (await ask("/api/artifacts/a1/stream", { range: `bytes=${start}-${start + more}` }))!;
    const got = await bytes(reply);
    const end = Math.min(999, start + more);
    expect(reply.headers.get("Content-Range")).toBe(`bytes ${start}-${end}/1000`);
    expect(got).toEqual([...BYTES.slice(start, end + 1)]);
  }));
});

test("without a connection the app opens from its saved copy, and only the app", async () => {
  await wait("install");
  offline();
  expect(await (await ask("/app/car", { mode: "navigate" }))!.text()).toBe("online /index.html");
  expect(await (await ask("/assets/car-1.js"))!.text()).toBe("online /assets/car-1.js");
  expect(ask("/", { mode: "navigate" })).toBeNull();
  expect(ask("/api/car/episodes")).toBeNull();
  expect(ask("/api/auth/logout", { method: "POST" })).toBeNull();
  expect(ask("/rss/token.xml")).toBeNull();
  expect(ask("https://i.ytimg.com/vi/x/hq.jpg")).toBeNull();
});

test("the app's copy is called complete only when every file is there, and what was lost is fetched again", async () => {
  const answers: boolean[] = [];
  const refresh = () => wait("message", { data: "refresh-shell", ports: [{ postMessage: (complete: boolean) => answers.push(complete) }] });
  await wait("install");
  caches.all.get("lucid-shell-one")!.delete("/assets/car-1.js");
  network.mockImplementationOnce(async () => Response.json(build)).mockRejectedValueOnce(new TypeError("dropped"));
  await refresh();
  await refresh();
  expect(answers).toEqual([false, true]);
  offline();
  await refresh();
  expect(answers).toEqual([false, true, false]);
  expect(await (await ask("/assets/car-1.js"))!.text()).toBe("online /assets/car-1.js");
});

test("with a connection the newest page is used, and an episode that isn't saved comes from the server", async () => {
  await wait("install");
  expect(await (await ask("/app", { mode: "navigate" }))!.text()).toBe("online /app");
  expect(await (await ask("/api/artifacts/other/stream", { range: "bytes=0-1" }))!.text()).toBe("online /api/artifacts/other/stream");
});

test("a page that takes too long opens from the saved copy", async () => {
  await wait("install");
  vi.useFakeTimers();
  network.mockReturnValue(new Promise(() => {}));
  const page = ask("/app/car", { mode: "navigate" })!;
  await vi.advanceTimersByTimeAsync(5000);
  expect(await (await page).text()).toBe("online /index.html");
  vi.useRealTimers();
});

test("a new build replaces the saved copy once it is complete, and keeps saved episodes", async () => {
  await wait("install");
  await save();
  build = { version: "two", files: ["/index.html", "/assets/car-2.js"] };
  network.mockImplementationOnce(async () => Response.json(build)).mockRejectedValueOnce(new TypeError("dropped"));
  await wait("message", { data: "refresh-shell" });
  offline();
  expect(await (await ask("/assets/car-1.js"))!.text()).toBe("online /assets/car-1.js"); // the old copy still works

  network.mockImplementation(async (input) => (String(input).includes("manifest") ? Response.json(build) : new Response("new")));
  await wait("message", { data: "refresh-shell" });
  expect(await caches.keys()).toEqual(expect.arrayContaining(["lucid-car-audio-v1", "lucid-shell-two"]));
  expect((await caches.keys()).some((name) => name.includes("one"))).toBe(false);
});
