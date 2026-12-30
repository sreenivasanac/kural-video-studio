import { expect, test } from "vitest";
import { ApiError } from "./api";
import { saveQueue } from "./save-queue";

const refusal = new ApiError(422, { code: "bad_range", message: "no" });
const lost = new ApiError(0, { code: "offline", message: "gone" });

/** A server that answers when the test says so. */
function server() {
  const asked: { change: string; answer: (problem?: unknown) => void }[] = [];
  const queue = saveQueue<string>((change) => new Promise<void>((resolve, reject) =>
    asked.push({ change, answer: (problem) => (problem ? reject(problem) : resolve()) })));
  const next = async (n: number) => {
    for (let i = 0; i < 20; i++) await Promise.resolve();
    expect(asked.length).toBe(n + 1);
    return asked[n]!;
  };
  return { queue, next, sent: () => asked.map(({ change }) => change) };
}

test("whoever relies on the settings waits for every change made before", async () => {
  const { queue, next } = server();
  void queue.add("speed");
  void queue.add("chapter");
  let settled = false;
  const done = queue.settle().then((problem) => ((settled = true), problem));
  (await next(0)).answer();
  const second = await next(1);
  expect([second.change, settled]).toEqual(["chapter", false]);
  second.answer();
  expect(await done).toBeNull();
});

test("a refused change is reported even when the next one is saved, and only once", async () => {
  const { queue, next } = server();
  void queue.add("chapter");
  void queue.add("speed");
  const done = queue.settle();
  (await next(0)).answer(refusal);
  (await next(1)).answer();
  expect(await done).toBe(refusal);
  expect(await queue.settle()).toBeNull();
});

test("a change lost on the way goes out again, first", async () => {
  const { queue, next, sent } = server();
  const first = queue.add("chapter");
  (await next(0)).answer(lost);
  expect(await first).toBe(lost);
  const again = queue.settle();
  (await next(1)).answer(lost);
  expect(await again).toBe(lost); // still not safe to go on
  const last = queue.add("speed");
  (await next(2)).answer();
  (await next(3)).answer();
  expect(await last).toBeNull();
  expect(sent()).toEqual(["chapter", "chapter", "chapter", "speed"]);
});

test("a later change queued during an active drain does not clear an earlier refusal", async () => {
  const { queue, next } = server();
  const a = queue.add("A");
  const b = queue.add("B");
  (await next(0)).answer(refusal);
  const second = await next(1);
  const c = queue.add("C");
  second.answer();
  (await next(2)).answer();
  expect(await a).toBe(refusal);
  expect(await b).toBeNull();
  expect(await c).toBeNull();
  expect(await queue.settle()).toBe(refusal);
  expect(await queue.settle()).toBeNull();
});
