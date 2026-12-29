import type { Job } from "@lucid/shared-types";
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { JobsProvider, useJobs } from "./jobs";

/** A stream the test opens, drops and feeds by hand. */
class Stream extends EventTarget {
  static CLOSED = 2;
  static last: Stream;
  readyState = 1;
  onopen = () => {};
  onerror = () => {};
  close() {}
  constructor() {
    super();
    Stream.last = this;
  }
  job(job: Partial<Job>) {
    this.dispatchEvent(new MessageEvent("job", { data: JSON.stringify(job) }));
  }
}

afterEach(() => (cleanup(), vi.unstubAllGlobals()));

function Page() {
  const { byVideo, connected, resynced } = useJobs();
  return <p>{JSON.stringify({ job: byVideo.v1?.status ?? null, connected, resynced })}</p>;
}
const shown = () => JSON.parse(screen.getByText(/connected/).textContent!);

test("progress from before a dropped connection isn't trusted after it", () => {
  vi.stubGlobal("EventSource", Stream);
  render(<JobsProvider><Page /></JobsProvider>);
  act(() => Stream.last.onopen());
  act(() => Stream.last.job({ video_id: "v1", status: "running" }));
  expect(shown()).toEqual({ job: "running", connected: true, resynced: 0 });
  act(() => Stream.last.onerror());
  expect(shown()).toEqual({ job: "running", connected: false, resynced: 0 });
  // The job ended meanwhile, too long ago for the server to say so again.
  act(() => Stream.last.onopen());
  expect(shown()).toEqual({ job: null, connected: true, resynced: 1 });
});
