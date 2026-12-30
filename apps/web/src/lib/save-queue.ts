import { ApiError } from "./api";

const refusal = (problem: unknown) => problem instanceof ApiError && problem.status >= 400 && problem.status < 500;

/** Saves changes one at a time, in the order they were made. A change that got lost on the way stays first in line
 *  and goes out again before anything else; one the server refused is dropped. */
export function saveQueue<T>(send: (change: T) => Promise<unknown>) {
  const waiting: T[] = [];
  let refused: unknown = null;
  let last: Promise<unknown> = Promise.resolve();
  /** What went wrong, or null when everything is saved. */
  const flush = () => (last = last.then(async () => {
    while (waiting.length) {
      try {
        await send(waiting[0]!);
      } catch (problem) {
        if (!refusal(problem)) return problem;
        refused = problem;
      }
      waiting.shift();
    }
    return refused;
  }));
  return {
    add(change: T) {
      refused = null; // someone who changes something else has seen what went wrong before
      waiting.push(change);
      return flush();
    },
    /** For what relies on the saved settings: go on only when this gives null. */
    async settle() {
      const problem = await flush();
      refused = null;
      return problem;
    },
  };
}
