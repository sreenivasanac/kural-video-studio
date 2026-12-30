/* Car Listen without a connection: the app's own files, and the episodes a person saved.
   It answers for nothing else, so everything online works as if it weren't here. */
const AUDIO = "lucid-car-audio-v1"; // filled and emptied by src/lib/offline-audio.ts
const SHELL = "lucid-shell-";
/** A weak signal shouldn't leave a blank page: after this long, open the saved copy. */
const PATIENCE_MS = 5000;

/** Keep a complete copy of the current build. The old copy goes only when the new one is there. */
async function refreshShell() {
  const reply = await fetch("/sw-manifest.json", { cache: "no-store" });
  if (!reply.ok) throw new Error(`The list of files didn't load (${reply.status})`);
  const { version, files } = await reply.json();
  const name = SHELL + version;
  const copy = await caches.open(name);
  const here = await Promise.all(files.map((file) => copy.match(file)));
  if (!here.every(Boolean)) await copy.addAll(files);
  for (const key of await caches.keys()) {
    if (key.startsWith(SHELL) && key !== name) await caches.delete(key);
  }
}

/** The bytes a player asked for, out of a saved file. */
async function serveRange(saved, range) {
  const file = await saved.blob();
  const type = saved.headers.get("Content-Type") ?? "audio/mp4";
  const headers = { "Content-Type": type, "Accept-Ranges": "bytes" };
  const asked = /^bytes=(\d*)-(\d*)$/.exec(range ?? "");
  if (!asked || (!asked[1] && !asked[2])) {
    return new Response(file, { headers: { ...headers, "Content-Length": String(file.size) } });
  }
  // "-500" is the last 500 bytes.
  const start = asked[1] ? Number(asked[1]) : Math.max(0, file.size - Number(asked[2]));
  const end = asked[1] && asked[2] ? Math.min(Number(asked[2]), file.size - 1) : file.size - 1;
  if (start > end) {
    return new Response(null, { status: 416, headers: { ...headers, "Content-Range": `bytes */${file.size}` } });
  }
  return new Response(file.slice(start, end + 1, type), {
    status: 206,
    headers: { ...headers, "Content-Length": String(end - start + 1), "Content-Range": `bytes ${start}-${end}/${file.size}` },
  });
}

async function openPage(request) {
  const saved = () => caches.match("/index.html");
  const online = fetch(request);
  const late = new Promise((resolve) => setTimeout(resolve, PATIENCE_MS));
  try {
    return (await Promise.race([online, late.then(saved)])) ?? (await online);
  } catch (problem) {
    const page = await saved();
    if (page) return page;
    throw problem;
  }
}

self.addEventListener("install", (event) => event.waitUntil(refreshShell().then(() => self.skipWaiting())));
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));
// Sent when the app opens and before an episode is saved: a new build changes the files, not this one.
// Whoever asked is told whether the copy is complete.
self.addEventListener("message", (event) => {
  if (event.data !== "refresh-shell") return;
  const answer = (complete) => event.ports[0]?.postMessage(complete);
  event.waitUntil(refreshShell().then(() => answer(true), () => answer(false)));
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const { origin, pathname } = new URL(request.url);
  if (request.method !== "GET" || origin !== self.location.origin) return;
  if (request.mode === "navigate") {
    if (pathname === "/app" || pathname.startsWith("/app/")) event.respondWith(openPage(request));
  } else if (/^\/api\/artifacts\/[^/]+\/stream$/.test(pathname)) {
    event.respondWith(
      caches.open(AUDIO).then((cache) => cache.match(pathname))
        .then((saved) => (saved ? serveRange(saved, request.headers.get("Range")) : fetch(request))),
    );
  } else if (pathname.startsWith("/assets/")) {
    // Their names change with their content, so a saved one is never out of date.
    event.respondWith(caches.match(request).then((saved) => saved ?? fetch(request)));
  } else if (/^\/(theme\.js|icon.*|manifest\.webmanifest)$/.test(pathname)) {
    event.respondWith(fetch(request).catch(async (problem) => {
      const saved = await caches.match(request);
      if (saved) return saved;
      throw problem;
    }));
  }
});
