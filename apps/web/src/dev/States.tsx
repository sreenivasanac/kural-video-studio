/* /states: every Phase 2 screen, option and state, drawn by the real components on made-up data.
   /states lists them; /states?s=<name> draws one. Only in `pnpm dev`: main.tsx leaves it out of a build. */
import { TipProvider } from "@lucid/companion-ui";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { SessionProvider } from "../lib/session";
import { setTheme } from "../lib/theme";
import { ToastProvider } from "../lib/toast";
import AppLayout from "../pages/AppLayout";
import CarListen from "../pages/CarListen";
import Settings from "../pages/Settings";
import VideoPage from "../pages/VideoPage";
import * as data from "./fixtures";

const NEVER = Symbol("still loading");
class Failure { constructor(readonly status: number, readonly message: string) {} }
type Replies = Record<string, unknown>;
type Scene = { group: string; title: string; path: string; page: ReactElement; replies?: Replies };

const video = (name: string, title: string, page = <VideoPage />, query = "?tab=summary"): Scene => ({
  group: "Studio", title, path: `/app/v/talk${query}`, page, replies: { "/videos/talk": data.VIDEOS[name] },
});
const car = (title: string, page = <CarListen saved={{ "car-1": true }} />, replies: Replies = {}, query = ""): Scene => ({
  group: "Car Listen", title, path: `/app/car${query}`, page, replies,
});
const settings = (title: string, hash: string, page = <Settings />, replies: Replies = {}): Scene => ({
  group: "Settings", title, path: `/app/settings${hash}`, page, replies,
});

const SCENES: Record<string, Scene> = {
  "studio-ready-deck": video("ready", "Pacing deck (recommended)"),
  "studio-ready-shelf": video("ready", "Versions shelf", <VideoPage pace="shelf" />),
  "studio-rendered-shelf": video("rendered", "Versions shelf, files ready", <VideoPage pace="shelf" />, "?tab=summary&play=faster"),
  "studio-analyze-deck": video("analyze", "Pauses not mapped yet"),
  "studio-analyzing-deck": video("analyzing", "Finding the pauses"),
  "studio-blocked-deck": video("blocked", "Sound couldn't be fetched"),
  "studio-nopauses-deck": video("no-pauses", "No long pauses"),
  "studio-wordsonly-deck": video("words-only", "Timed from the words alone"),
  "studio-file-deck": video("file", "Direct video file"),
  "studio-xembed-deck": video("on-x", "Post on X with no file"),
  "studio-rendering-deck": video("rendering", "Rendering, with a second file waiting"),
  "studio-rendered-deck": video("rendered", "Files ready, playing the faster one", <VideoPage />, "?tab=summary&play=faster"),
  "studio-failed-deck": video("failed", "Render failed, storage full"),
  "studio-needsupload-deck": video("needs-upload", "Render needs the file"),
  "studio-worst-deck": video("worst-case", "Worst-case text"),
  "drawer-default-side": { ...video("ready", "Tune pacing, from defaults", <VideoPage tuning />), group: "Tune pacing" },
  "drawer-changed-side": { ...video("tuned", "Tune pacing, changed for this video", <VideoPage tuning />), group: "Tune pacing" },
  "car-ready-player": car("Player first (recommended)"),
  "car-ready-queue": car("Queue first", <CarListen layout="queue" saved={{ "car-1": true }} />),
  "car-saving-player": car("Saving offline", <CarListen saved={{ "car-1": 0.4 }} />),
  "car-offline-player": car("Offline, saved episode", <CarListen offline saved={{ "car-1": true }} />),
  "car-notsaved-player": car("Offline, episode not saved", <CarListen offline saved={{ "car-1": true }} />, {}, "?episode=car-3"),
  "car-nofeed-player": car("Podcast feed not set up", undefined, { "/rss": data.NO_FEED }),
  "car-empty-player": car("No episodes", undefined, { "/car/episodes": [] }),
  "car-loading-player": car("Loading", undefined, { "/car/episodes": NEVER }),
  "car-error-player": car("Didn't load", undefined, { "/car/episodes": new Failure(500, "Lucid had a problem. Try again in a moment.") }),
  "car-worst-player": car("Worst-case text", undefined, { "/car/episodes": [data.WORST_EPISODE, ...data.EPISODES] }),
  "settings-listening-groups": settings("Grouped screens (recommended)", "#listening"),
  "settings-listening-index": settings("One long page with an index", "#pacing", <Settings layout="index" />),
  "settings-menu-groups": settings("Opening screen", ""),
  "settings-writing-groups": settings("Writing", "#writing"),
  "settings-access-groups": settings("Keys and sign-in", "#access"),
  "settings-usage-groups": settings("Spending", "#usage"),
  "settings-storage-groups": settings("Storage", "#storage"),
  "settings-storagefull-groups": settings("Storage nearly full, worst-case title", "#storage", undefined, { "/settings/storage": data.STORAGE_FULL }),
  "settings-ceiling-groups": settings("Hosted server's limits", "#limits", undefined, {
    "/settings": { ...data.SETTINGS, deployment_mode: "hosted", ceilings: { confirm_micro_usd: 1e6, per_job_micro_usd: 5e6, monthly_micro_usd: 15e6 }, limits: { ...data.SETTINGS.limits, per_job_micro_usd: 8e6 } },
  }),
  "settings-empty-groups": settings("No presets, no podcast key", "#channels", undefined, { "/presets": [], "/rss": data.NO_FEED }),
  "settings-loading-groups": settings("Loading", "#listening", undefined, { "/settings": NEVER, "/presets": NEVER, "/rss": NEVER }),
  "settings-error-groups": settings("Didn't load", "#storage", undefined, { "/settings/storage": new Failure(500, "Lucid had a problem. Try again in a moment.") }),
  "settings-preset-groups": settings("Edit a channel preset", "#channels", <Settings editing="p1" />),
  "settings-replace-groups": settings("Replace the podcast link", "#podcast", <Settings replacing />),
};

const BASE: Replies = {
  "/auth/session": data.SESSION, "/settings/models": data.MODELS, "/settings": data.SETTINGS, "/settings/providers": data.PROVIDERS,
  "/auth/passkeys": [], "/auth/tokens": [], "/presets": data.CHANNELS, "/rss": data.FEED, "/settings/storage": data.STORAGE, "/car/episodes": data.EPISODES, "/uploads": [],
};

/** Answer Lucid's own requests here, and never touch a server. */
function pretend(replies: Replies) {
  const all = { ...BASE, ...replies };
  const real = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const { pathname } = new URL(String(input instanceof Request ? input.url : input), location.href);
    if (!pathname.startsWith("/api/")) return real(input, init);
    const path = pathname.slice(4);
    const send = (body: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
    if (init?.method === "PATCH" && path.endsWith("/overrides")) {
      const now = all["/videos/talk"] as (typeof data.VIDEOS)[string];
      const change = JSON.parse(String(init.body));
      const next = change
        ? { ...now, overrides: { ...now.overrides, ...change }, effective_pacing: { ...now.effective_pacing, ...change } }
        : { ...now, overrides: {}, effective_pacing: data.PACING };
      all["/videos/talk"] = next;
      return send(next);
    }
    if (init?.method && init.method !== "GET") return send({});
    const reply = all[path];
    if (reply === NEVER) return new Promise(() => {});
    if (reply instanceof Failure) return send({ detail: { code: "failed", message: reply.message } }, reply.status);
    return reply === undefined ? send({ detail: { code: "failed", message: "No made-up answer for this" } }, 404) : send(reply);
  };
  window.EventSource = class { close() {} addEventListener() {} } as unknown as typeof EventSource;
  localStorage.setItem("lucid-car-place:car-1", "56");
  localStorage.setItem("lucid-car-place:car-worst", "70");
}

const params = new URLSearchParams(location.search);
const scene = SCENES[params.get("s") ?? ""];
if (scene) pretend(scene.replies ?? {});
const theme = params.get("theme");
if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;

/** For the screenshot script. */
Object.assign(window, { SCENES: Object.fromEntries(Object.entries(SCENES).map(([name, { group, title }]) => [name, { group, title }])) });

export default function States() {
  if (scene) {
    return (
      <MemoryRouter initialEntries={[scene.path]}>
        <SessionProvider>
          <ToastProvider>
            <TipProvider>
              <Routes>
                <Route path="/app" element={<AppLayout />}>
                  <Route path="v/:id" element={scene.page} />
                  <Route path="car" element={scene.page} />
                  <Route path="settings" element={scene.page} />
                </Route>
                <Route path="*" element={<p>This link leaves the preview.</p>} />
              </Routes>
            </TipProvider>
          </ToastProvider>
        </SessionProvider>
      </MemoryRouter>
    );
  }
  const groups = [...new Set(Object.values(SCENES).map((one) => one.group))];
  return (
    <main className="states">
      <h1>States</h1>
      <div className="seg seg-fit">
        <button type="button" onClick={() => (setTheme("dark"), location.reload())}>Dark</button>
        <button type="button" onClick={() => (setTheme("light"), location.reload())}>Light</button>
      </div>
      {groups.map((group) => (
        <section key={group}>
          <h2>{group}</h2>
          {Object.entries(SCENES).filter(([, one]) => one.group === group).map(([name, one]) => (
            <figure key={name}>
              <figcaption><a href={`/states?s=${name}`}>{one.title}</a></figcaption>
              <iframe loading="lazy" title={`${one.title}, desktop`} src={`/states?s=${name}`} width={1440} height={900} />
              <iframe loading="lazy" title={`${one.title}, phone`} src={`/states?s=${name}`} width={390} height={900} />
            </figure>
          ))}
        </section>
      ))}
    </main>
  );
}
