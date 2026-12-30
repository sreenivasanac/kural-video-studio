import { clock, Tip } from "@lucid/companion-ui";
import type { Job, Rendered, Video } from "@lucid/shared-types";
import { Download, SlidersHorizontal } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { isActive } from "../lib/jobs";
import { longPauses, type Surface } from "../lib/live-pace";
import type { Shown } from "../lib/modules";
import { isStale, playedLength, PRESETS, presetOf, renderedLength, size, timeLeft, type RenderKind } from "../lib/pace";

export type Version = "original" | "live" | "faster";
type Props = {
  video: Video;
  renders: Job[];
  /** The player that plays the original here. Null when the page has none Lucid can control. */
  surface: Surface | null;
  rates: number[] | undefined;
  version: Version;
  modules: Shown;
  connected: boolean;
  onVersion: (version: Version) => void;
  onPreset: (id: string) => void;
  onTune: () => void;
  onAnalyze: () => void;
  onRender: (kind: RenderKind) => void;
  onStop: (job: Job) => void;
  onUpload: () => void;
};
/** Lucid doesn't know how long a talk is until it could look at it once. */
const lengthLabel = (video: Video, sec: number) => (video.duration_sec ? clock(sec) : undefined);
type Row = { name: string; detail: ReactNode; length?: string; act?: ReactNode; bad?: boolean; job?: Job };

/** Every version of the talk is a row with its length. Picking a row plays it. */
export function PaceShelf(props: Props) {
  const { video, version, modules, onVersion, onPreset, onTune } = props;
  const pacing = video.effective_pacing;
  const rows: (Row & { id: string; can: boolean })[] = [
    { id: "original", name: "Original", detail: "As it was recorded", length: lengthLabel(video, video.duration_sec), can: true },
  ];
  if (modules.pace) rows.push({ id: "live", ...liveRow(props) });
  if (modules.files) {
    rows.push({ id: "faster", can: Boolean(video.paced_mp4), ...fileRow(props, "pace_mp4") });
    rows.push({ id: "car", can: false, ...fileRow(props, "car_m4a") });
  }
  if (rows.length === 1) return null;
  return (
    <section className="pace" aria-label="Pacing">
      <div className="shelf-head">
        <div className="seg presets" role="group" aria-label="Pacing preset">
          {PRESETS.map(({ id, label }) => (
            <button key={id} type="button" aria-pressed={presetOf(pacing) === id} onClick={() => onPreset(id)}>{label}</button>
          ))}
        </div>
        <button type="button" className="btn sm" onClick={onTune}>
          <SlidersHorizontal size={16} strokeWidth={1.75} aria-hidden /> Tune pacing
        </button>
      </div>
      <ul>
        {rows.map((row) => (
          <li key={row.id} className={version === row.id ? "on" : ""}>
            <label>
              {row.id !== "car" && (
                <input
                  type="radio"
                  name="version"
                  checked={version === row.id}
                  disabled={!row.can}
                  onChange={() => onVersion(row.id as Version)}
                />
              )}
              <span>
                <b>{row.name}</b>
                <span className={row.bad ? "bad" : "quiet"} role={row.bad ? "alert" : undefined}>{row.detail}</span>
              </span>
            </label>
            <span className="num">{row.length}</span>
            <span className="shelf-act">{row.act}</span>
            {row.job && (
              <div className="prog" role="progressbar" aria-label={row.job.label} aria-valuenow={row.job.progress} aria-valuemin={0} aria-valuemax={100}>
                <i style={{ transform: `scaleX(${row.job.progress / 100})` }} />
              </div>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** A job that is waiting or running, in place of what the row says otherwise. */
function working({ connected, onStop }: Props, job: Job): Pick<Row, "detail" | "act" | "job"> {
  return {
    job,
    detail: !connected ? "Reconnecting" : job.status === "queued" ? "Waiting to start" : (
      <>
        {job.label || "Starting"}, <span className="num">{job.progress}%</span>
        {job.eta_sec != null && <>. {timeLeft(job.eta_sec)}</>}
      </>
    ),
    act: <button className="btn sm" aria-label={`Stop: ${job.label || "Waiting to start"}`} onClick={() => onStop(job)}>Stop</button>,
  };
}

/** What went wrong, and the one thing that fixes it. */
function broken({ video, onUpload }: Props, job: Job, again: () => void): Pick<Row, "detail" | "act" | "bad"> {
  let act = <button className="btn sm" onClick={again}>Try again</button>;
  // The file may have been added since.
  const here = job.kind === "pace_mp4" ? video.artifact?.kind === "video" : video.artifact;
  if (job.error_code === "needs_upload" && !here) {
    act = <button className="btn sm" onClick={onUpload}>Upload the file</button>;
  }
  if (job.error_code === "storage_full") act = <Link className="btn sm" to="/app/settings#storage">Open Storage</Link>;
  return { bad: true, detail: job.error_message, act };
}

/** What Natural Pace can honestly promise on this player. */
function liveRow(props: Props): Row & { can: boolean } {
  const { video, renders, surface, rates, onAnalyze, onUpload } = props;
  const name = "Natural Pace";
  const map = video.silence_map;
  if (!surface) {
    const upload = <button className="btn sm" onClick={onUpload}>Upload the file</button>;
    if (video.platform === "x") return { name, can: false, detail: "Live pacing isn't available on X embeds", act: upload };
    return { name, can: false, detail: "Nothing plays on this page for Lucid to pace", act: upload };
  }
  const job = renders.find((one) => one.kind === "pace_map");
  if (job && isActive(job)) return { name, can: Boolean(map), ...working(props, job) };
  if (!map) {
    if (job?.status === "failed") return { name, can: false, ...broken(props, job, onAnalyze) };
    return {
      name, can: false, detail: "Lucid hasn't listened for the pauses yet",
      act: <button className="btn sm" onClick={onAnalyze}>Analyze to enable</button>,
    };
  }
  let detail = "Shortens every pause";
  if (surface === "youtube") detail = longPauses(map).length ? "Skips long pauses" : "No long pauses detected";
  // Without the sound, Lucid only knows when words are said.
  if (!map.music_analyzed) detail += ". Timed from the words alone, so chanting and music may be skipped too";
  return {
    name, can: true, detail,
    length: lengthLabel(video, playedLength(video.duration_sec, map, video.effective_pacing, surface, rates)),
    act: map.music_analyzed ? null : <button className="btn sm" onClick={onAnalyze}>Analyze the sound</button>,
  };
}

const FILES = {
  pace_mp4: { name: "Faster video", empty: "An MP4 to keep", render: "Render Faster MP4" },
  car_m4a: { name: "Car audio", empty: "For the drive, and your podcast app", render: "Render Car Audio" },
};

/** One file Lucid can make: not made, waiting, being made, failed, or ready. */
function fileRow(props: Props, kind: RenderKind): Row {
  const { video, renders, onRender } = props;
  const { name, empty, render } = FILES[kind];
  const file = kind === "pace_mp4" ? video.paced_mp4 : video.car_m4a;
  const job = renders.find((one) => one.kind === kind);
  const length = lengthLabel(video, renderedLength(video.duration_sec, video.silence_map, video.effective_pacing));
  const made = file ? clock(file.duration_ms / 1000) : undefined;
  if (job && isActive(job)) return { name, length: made, ...working(props, job) };
  if (job?.status === "failed") return { name, length: made, ...broken(props, job, () => onRender(kind)) };
  if (!file) {
    return {
      name, detail: empty, length: length && `~${length}`,
      act: <button className="btn sm" onClick={() => onRender(kind)}>{render}</button>,
    };
  }
  const facts = [size(file.size_bytes)];
  if (kind === "car_m4a" && file.pinned) facts.push("in your podcast feed");
  const stale = isStale(file.pacing, video.effective_pacing);
  if (stale) facts.push("made with other settings");
  return {
    name, detail: facts.join(", "), length: made,
    act: (
      <>
        {stale && <button className="btn sm" onClick={() => onRender(kind)}>Render again</button>}
        {kind === "car_m4a" ? (
          <Link className="btn sm" to={`/app/car?episode=${file.id}`}>Open Car Listen</Link>
        ) : (
          <Save file={file} />
        )}
      </>
    ),
  };
}

const Save = ({ file }: { file: Rendered }) => (
  <Tip text="Download" side="top">
    <a className="icbtn" href={`/api/artifacts/${file.id}/stream`} download aria-label="Download the faster video">
      <Download size={18} strokeWidth={1.75} aria-hidden />
    </a>
  </Tip>
);
