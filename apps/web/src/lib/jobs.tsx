import type { Job } from "@lucid/shared-types";
import { createContext, use, useEffect, useState, type ReactNode } from "react";

type Jobs = { byVideo: Record<string, Job>; connected: boolean };
const Context = createContext<Jobs>({ byVideo: {}, connected: true });
const RETRY_MS = 5000;

/** Live job progress. The browser reconnects by itself and the server replays what was missed. */
export function JobsProvider({ children }: { children: ReactNode }) {
  const [jobs, setJobs] = useState<Jobs>({ byVideo: {}, connected: true });

  useEffect(() => {
    let source: EventSource;
    let timer = 0;
    function connect() {
      source = new EventSource("/api/events/stream");
      source.onopen = () => setJobs((now) => ({ ...now, connected: true }));
      source.addEventListener("job", (event) => {
        const job: Job = JSON.parse(event.data);
        setJobs((now) => ({ connected: true, byVideo: { ...now.byVideo, [job.video_id]: job } }));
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
