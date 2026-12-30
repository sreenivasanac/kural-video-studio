import { ApiError } from "./api";

const refusal = (problem: unknown) => problem instanceof ApiError && problem.status >= 400 && problem.status < 500;

interface Entry<T> {
  change: T;
  done: (problem: unknown) => void;
}

/** Saves changes one at a time, in the order they were made. A change that got lost on the way stays first in line
 *  and goes out again before anything else; one the server refused is dropped. */
export function saveQueue<T>(send: (change: T) => Promise<unknown>) {
  const waiting: Entry<T>[] = [];
  let unsettled: unknown = null;
  let running: Promise<unknown> | null = null;
  let runningId = 0;
  /** Drain pending entries once, returning the first refusal or transport error. */
  const drain = () => {
    if (running) return running;
    if (!waiting.length) return Promise.resolve(unsettled);
    const id = ++runningId;
    const clear = () => {
      if (runningId === id) running = null;
    };
    const task = (async () => {
      let first: unknown = null;
      while (waiting.length) {
        const head = waiting[0]!;
        try {
          await send(head.change);
          waiting.shift();
          if (!waiting.length) clear();
          head.done(null);
        } catch (problem) {
          if (!refusal(problem)) {
            clear();
            for (const entry of waiting) {
              entry.done(problem);
              entry.done = () => {};
            }
            return problem;
          }
          waiting.shift();
          first ??= problem;
          unsettled ??= problem;
          if (!waiting.length) clear();
          head.done(problem);
        }
      }
      clear();
      return first ?? unsettled;
    })().finally(clear);
    running = task;
    return task;
  };
  return {
    add(change: T) {
      if (!running) unsettled = null; // someone who changes something else after a finished drain saw what went wrong
      const promise = new Promise<unknown>((resolve) => {
        waiting.push({ change, done: resolve });
      });
      void drain();
      return promise;
    },
    /** For what relies on the saved settings: go on only when this gives null. */
    async settle() {
      const problem = (await drain()) ?? unsettled;
      unsettled = null;
      return problem;
    },
  };
}
