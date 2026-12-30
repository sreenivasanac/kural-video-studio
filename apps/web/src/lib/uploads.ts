import type { Engine, Upload } from "@lucid/shared-types";
import { api, ApiError } from "./api";

/** An unfinished upload this browser remembers. The browser can't keep the file itself, so the person picks it again. */
export type Unfinished = { id: string; name: string; size: number; modified: number; engine?: Engine } & Purpose;
/** What the file is for: a new video, or the file of one that is here. Of that one, `read` also reads the talk,
 *  which can cost money; without it the file is only played and rendered. */
export type Purpose = { videoId?: string; read?: boolean };

const KEY = "lucid-upload";
const TRIES = 4;

export function unfinished(): Unfinished | null {
  try {
    return JSON.parse(localStorage.getItem(KEY) ?? "null");
  } catch {
    return null;
  }
}

function remember(upload: Unfinished | null) {
  try {
    if (upload) localStorage.setItem(KEY, JSON.stringify(upload));
    else localStorage.removeItem(KEY);
  } catch {
    // Storage is blocked: the upload works, but can't be picked up after a reload.
  }
}

export const sameFile = (saved: Unfinished, file: File) =>
  saved.name === file.name && saved.size === file.size && saved.modified === file.lastModified;

const wait = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener("abort", () => (clearTimeout(timer), reject(new DOMException("Stopped", "AbortError"))), { once: true });
  });

/** Send the file in pieces, skipping those the server already has. Returns the upload's id. */
export async function sendFile(
  file: File,
  options: Purpose & { engine?: Engine; signal: AbortSignal; onProgress: (sent: number) => void },
): Promise<string> {
  const { signal, onProgress, videoId, read, engine } = options;
  const saved = unfinished();
  let upload: Upload | null = null;
  if (saved && sameFile(saved, file) && saved.videoId === videoId) {
    // The server forgets unfinished uploads after a while. Then this is simply a new one.
    upload = await api<Upload>("GET", `/uploads/${saved.id}`, undefined, signal).catch((error) => {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    });
  }
  upload ??= await api<Upload>("POST", "/uploads/init", { name: file.name, size: file.size, video_id: videoId }, signal);
  remember({ id: upload.upload_id, name: file.name, size: file.size, modified: file.lastModified, videoId, read, engine });

  const size = upload.chunk_size_bytes;
  const have = new Set(upload.received_chunks);
  let sent = upload.received_bytes;
  onProgress(sent);
  for (let n = 0; n * size < file.size; n++) {
    if (have.has(n)) continue;
    const piece = file.slice(n * size, (n + 1) * size);
    await sendPiece(`/uploads/${upload.upload_id}/chunk/${n}`, piece, signal);
    sent += piece.size;
    onProgress(sent);
  }
  return upload.upload_id;
}

async function sendPiece(path: string, piece: Blob, signal: AbortSignal) {
  for (let attempt = 1; ; attempt++) {
    try {
      return await api("PUT", path, piece, signal);
    } catch (error) {
      // Only a lost connection or a server hiccup is worth repeating.
      const again = error instanceof ApiError && (error.status === 0 || error.status >= 500);
      if (!again || attempt === TRIES) throw error;
      await wait(1000 * 2 ** (attempt - 1), signal);
    }
  }
}

export const forgetUpload = () => remember(null);

export async function discardUpload(id: string) {
  remember(null);
  await api("DELETE", `/uploads/${id}`).catch(() => {
    // The server removes abandoned uploads by itself.
  });
}
