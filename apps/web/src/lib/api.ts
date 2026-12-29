import type { ErrorDetail } from "@lucid/shared-types";

/** An error the person can read. `code` is stable; `message` is plain English from the server. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly detail: ErrorDetail,
  ) {
    super(detail.message);
  }
  get code() {
    return this.detail.code;
  }
}

let csrfToken = "";
export const setCsrfToken = (token: string) => {
  csrfToken = token;
};

/** Fired when a signed-in page finds out that its session has ended. */
export const SIGNED_OUT = "lucid:signed-out";

async function failure(reply: Response): Promise<ApiError> {
  const body = await reply.json().catch(() => null);
  const detail = body?.detail;
  if (detail?.message) return new ApiError(reply.status, detail);
  const message =
    reply.status === 422 ? "Something in the form isn't right. Check it and try again." : "Lucid had a problem. Try again in a moment.";
  return new ApiError(reply.status, { code: "failed", message });
}

export async function api<T>(
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
  path: string,
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const headers: Record<string, string> = {};
  const raw = body instanceof Blob;
  if (method !== "GET") headers["X-CSRF-Token"] = csrfToken;
  if (body !== undefined) headers["Content-Type"] = raw ? "application/octet-stream" : "application/json";
  let reply: Response;
  try {
    reply = await fetch(`/api${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
      signal,
    });
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new ApiError(0, { code: "offline", message: "Can't reach Lucid. Check your connection and try again." });
  }
  if (!reply.ok) {
    if (reply.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event(SIGNED_OUT));
    throw await failure(reply);
  }
  return reply.status === 204 ? (undefined as T) : reply.json();
}

export const messageOf = (error: unknown) =>
  error instanceof Error ? error.message : "Something went wrong. Try again.";
