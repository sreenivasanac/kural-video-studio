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

test("a render is kept apart from the reading of the same video, and from the other render", () => {
  let seen!: ReturnType<typeof useJobs>;
  const Look = () => ((seen = useJobs()), null);
  vi.stubGlobal("EventSource", Stream);
  render(<JobsProvider><Look /></JobsProvider>);
  act(() => Stream.last.onopen());
  act(() => Stream.last.job({ video_id: "v1", kind: "ingest", status: "running" }));
  act(() => Stream.last.job({ video_id: "v1", kind: "pace_mp4", status: "running", eta_sec: 80 }));
  act(() => Stream.last.job({ video_id: "v1", kind: "car_m4a", status: "queued" }));
  expect(seen.byVideo.v1).toMatchObject({ kind: "ingest", status: "running" });
  expect(seen.renders.v1).toMatchObject({ pace_mp4: { eta_sec: 80 }, car_m4a: { status: "queued" } });
});
