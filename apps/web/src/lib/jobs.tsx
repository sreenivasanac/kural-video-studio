import type { Job } from "@lucid/shared-types";
import { createContext, use, useEffect, useState, type ReactNode } from "react";

/** `resynced` counts reconnections. Events may be missing after one, so whoever shows saved data fetches it again. */
type Jobs = { byVideo: Record<string, Job>; connected: boolean; resynced: number };
const START: Jobs = { byVideo: {}, connected: true, resynced: 0 };
const Context = createContext<Jobs>(START);
const RETRY_MS = 5000;

/** Live job progress. The browser reconnects by itself and the server replays recent events, but it only keeps
 *  some, so after a reconnection nothing remembered from before is trusted. */
export function JobsProvider({ children }: { children: ReactNode }) {
  const [jobs, setJobs] = useState<Jobs>(START);

  useEffect(() => {
    let source: EventSource;
    let timer = 0;
    let opened = false;
    function connect() {
      source = new EventSource("/api/events/stream");
      source.onopen = () => {
        const again = opened;
        opened = true;
        setJobs((now) => (again ? { byVideo: {}, connected: true, resynced: now.resynced + 1 } : { ...now, connected: true }));
      };
      source.addEventListener("job", (event) => {
        const job: Job = JSON.parse(event.data);
        setJobs((now) => ({ ...now, connected: true, byVideo: { ...now.byVideo, [job.video_id]: job } }));
      });
      source.onerror = () => {
        setJobs((now) => ({ ...now, connected: false }));
        // An HTTP error (a restarting server) closes the stream for good, so open a new one.
        if (source.readyState === EventSource.CLOSED) timer = window.setTimeout(connect, RETRY_MS);
      };
    }
    connect();
    return () => {
      clearTimeout(timer);
      source.close();
    };
  }, []);

  return <Context value={jobs}>{children}</Context>;
}

export const useJobs = () => use(Context);
export const isActive = (job?: Job | null) => job?.status === "queued" || job?.status === "running";
