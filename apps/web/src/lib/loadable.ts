import type { Loadable } from "@lucid/companion-ui";
import type { Comments } from "@lucid/shared-types";

export const LOADING = { state: "loading" } as const;
export const ready = <T>(data: T): Loadable<T> => ({ state: "ready", data });

/** Turn the server's answer about comments into something to show. */
export function commentsView(found: Comments): Loadable<Comments> {
  if (found.status === "ok") return ready(found);
  return { state: "message", message: found.message ?? "No comments to show." };
}
