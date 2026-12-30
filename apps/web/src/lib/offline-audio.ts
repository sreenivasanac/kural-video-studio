import type { CarEpisode } from "@lucid/shared-types";
import { ApiError } from "./api";

/* Episodes saved on this device. The sound goes into Cache Storage, where public/sw.js plays it from;
   the title, chapters and words go into IndexedDB. Signing out empties both. */
const AUDIO = "lucid-car-audio-v1"; // also in public/sw.js
const DATABASE = "lucid-offline-v1";
const SAVED = "saved";
/** The titles seen last time online, so an episode that isn't here can be named instead of missing. */
const SEEN = "seen";
const OWNER = "lucid-offline-owner";
const SHELL_WAIT_MS = 30_000;
/** Stops the saves under way when this device is emptied, so none of them puts an episode back afterwards. */
let saving = new AbortController();

const address = (id: string) => `/api/artifacts/${id}/stream`;
export const canSave = () => "caches" in window && "indexedDB" in window && "serviceWorker" in navigator;

const settled = <T>(request: IDBRequest<T>) =>
  new Promise<T>((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });

/** Open, do one thing, close. An open connection would block the wipe on signing out. */
async function store<T>(name: string, mode: IDBTransactionMode, act: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const opening = indexedDB.open(DATABASE, 1);
  opening.onupgradeneeded = () => {
    for (const one of [SAVED, SEEN]) opening.result.createObjectStore(one, { keyPath: "id" });
  };
  const database = await settled(opening);
  try {
    const transaction = database.transaction(name, mode);
    const done = new Promise<void>((resolve, reject) => {
      transaction.oncomplete = () => resolve();
      transaction.onabort = transaction.onerror = () => reject(transaction.error);
    });
    const [result] = await Promise.all([settled(act(transaction.objectStore(name))), done]);
    return result;
  } finally {
    database.close();
  }
}

/** The episodes whose sound and words are both still here: a browser may clear one of them. */
export async function savedEpisodes(): Promise<CarEpisode[]> {
  if (!canSave()) return [];
  const [episodes, cache] = await Promise.all([
    store<CarEpisode[]>(SAVED, "readonly", (all) => all.getAll()),
    caches.open(AUDIO),
  ]);
  const here = await Promise.all(episodes.map(async ({ id }) => Boolean(await cache.match(address(id)))));
  return episodes.filter((_, i) => here[i]);
}

export async function rememberSeen(episodes: CarEpisode[]) {
  if (!canSave()) return;
  await store(SEEN, "readwrite", (all) => all.put({ id: SEEN, episodes: episodes.map((one) => ({ ...one, chapters: [], lines: [] })) }));
}

/** What to show without a connection: the saved ones in full, and the names of the rest. */
export async function offlineEpisodes(): Promise<CarEpisode[]> {
  if (!canSave()) return [];
  const saved = await savedEpisodes();
  const seen = await store<{ episodes: CarEpisode[] } | undefined>(SEEN, "readonly", (all) => all.get(SEEN));
  const full = new Map(saved.map((episode) => [episode.id, episode]));
  const known = (seen?.episodes ?? []).map((one) => full.get(one.id) ?? one);
  return [...known, ...saved.filter((one) => !known.includes(one))];
}

/** Without the app's own files there is no page to play the sound on, so public/sw.js has to say that it has them
 *  all. Asked every time: the browser or the person may have cleared some since. */
async function keepShell() {
  if (!import.meta.env.PROD) return;
  let timer = 0;
  const late = new Promise<boolean>((resolve) => (timer = window.setTimeout(resolve, SHELL_WAIT_MS, false)));
  const complete = await Promise.race([startOffline(), late]).catch(() => false);
  clearTimeout(timer);
  if (!complete) throw new Error("Lucid couldn't save its own page, so this wouldn't open without a connection. Try saving it again.");
}

export async function saveEpisode(episode: CarEpisode, onProgress: (share: number) => void) {
  const { signal } = saving;
  await keepShell();
  const reply = await fetch(address(episode.id), { signal }).catch(() => {
    throw new ApiError(0, { code: "offline", message: "The connection dropped. Try saving it again." });
  });
  if (!reply.ok || !reply.body) throw new Error("This episode's file is gone. Render the car audio again.");
  const total = Number(reply.headers.get("Content-Length")) || episode.size_bytes;
  let arrived = 0;
  const counted = reply.body.pipeThrough(new TransformStream<Uint8Array, Uint8Array>({
    transform(piece, sink) {
      arrived += piece.byteLength;
      onProgress(Math.min(1, arrived / total));
      sink.enqueue(piece);
    },
  }));
  const cache = await caches.open(AUDIO);
  try {
    await cache.put(address(episode.id), new Response(counted, { headers: { "Content-Type": reply.headers.get("Content-Type") ?? "audio/mp4" } }));
    if (arrived !== total) throw new Error("cut short");
    signal.throwIfAborted();
    await store(SAVED, "readwrite", (all) => all.put(episode));
  } catch (problem) {
    await cache.delete(address(episode.id));
    const full = (problem as Error).name === "QuotaExceededError";
    throw new Error(full ? "This device is out of space. Remove a saved episode first." : "The connection dropped. Try saving it again.");
  }
  // Ask the browser not to clear it when the device runs low. Some say no, and the episode is still saved.
  void navigator.storage?.persist?.().catch(() => false);
}

export async function removeEpisode(id: string) {
  await (await caches.open(AUDIO)).delete(address(id));
  await store(SAVED, "readwrite", (all) => all.delete(id));
}

const storageBlocked = (problem: unknown) =>
  problem instanceof DOMException && problem.name === "SecurityError";

export async function wipeOffline() {
  saving.abort();
  saving = new AbortController();
  if (canSave()) {
    await caches.delete(AUDIO);
    await settled(indexedDB.deleteDatabase(DATABASE));
  }
  try {
    localStorage.removeItem(OWNER); // last: if emptying failed, the next person's sign-in tries again
  } catch {
    // Storage is blocked: nothing was kept under OWNER.
  }
}

/** Somebody else signed in here after a session that ended by itself: the last person's episodes go. */
export async function keepFor(userId: string) {
  let owner: string | null;
  try {
    owner = localStorage.getItem(OWNER);
  } catch (problem) {
    if (!canSave()) return;
    try {
      await wipeOffline();
    } catch (wipeError) {
      if (!storageBlocked(wipeError)) throw wipeError;
    }
    return;
  }
  if (owner && owner !== userId) await wipeOffline();
  try {
    localStorage.setItem(OWNER, userId);
  } catch (problem) {
    if (!storageBlocked(problem)) throw problem;
  }
}

/** Keep the app's own files on this device, and say whether they are all here now. Built site only: in development
 *  the files change under the worker. */
export async function startOffline(): Promise<boolean> {
  if (!import.meta.env.PROD || !canSave()) return false;
  await navigator.serviceWorker.register("/sw.js");
  const { active } = await navigator.serviceWorker.ready;
  return new Promise((resolve) => {
    const { port1, port2 } = new MessageChannel();
    port1.onmessage = ({ data }) => (port1.close(), resolve(data === true));
    active!.postMessage("refresh-shell", [port2]);
  });
}
