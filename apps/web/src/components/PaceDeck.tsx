import { clock, SwitchRow, Tip } from "@lucid/companion-ui";
import { Download, SlidersHorizontal } from "lucide-react";
import { Link } from "react-router-dom";
import { isActive } from "../lib/jobs";
import {
  longPauses, pacedLength, PRESETS, presetOf, size, timeLeft,
  type PacedVideo, type Rendered, type RenderJob, type RenderKind, type Surface,
} from "../lib/pace";

export type Playing = "original" | "faster";
export type PaceProps = {
  video: PacedVideo;
  surface: Surface;
  live: boolean;
  playing: Playing;
  connected: boolean;
  onLive: (on: boolean) => void;
  onPlay: (version: Playing) => void;
  onPreset: (id: string) => void;
  onTune: () => void;
  onAnalyze: () => void;
  onRender: (kind: "pace_mp4" | "car_m4a") => void;
  onStop: (job: RenderJob) => void;
  onUpload: () => void;
};

const newest = (video: PacedVideo, kind: RenderKind) => video.render_jobs.findLast((job) => job.kind === kind);
const failed = (job?: RenderJob) => (job?.status === "failed" ? job : undefined);
/** Can't be fixed by trying again, only by giving Lucid the file. */
const NEEDS_FILE = ["needs_upload", "blocked", "too_large"];

/** What live pacing can honestly promise on this player, and the one thing to do when it can't. */
function liveState({ video, surface, playing, onAnalyze }: PaceProps) {
  const { silence_map: map, effective_pacing: pacing, duration_sec } = video;
  const mapping = newest(video, "pace_map");
  const speed = `${pacing.speech_speed}x`;
  if (playing === "faster") return { state: "cut", text: "Playing the faster video. Its pauses are already short" } as const;
  if (surface === "post") return { state: "off", text: "Live pacing isn't available on X embeds" } as const;
  if (isActive(mapping)) return { state: "mapping", job: mapping!, text: "Finding the pauses" } as const;
  if (!map) {
    return {
      state: "unknown",
      text: failed(mapping)?.error_message ?? "Lucid hasn't listened for the pauses yet",
      action: <button className="btn sm" onClick={onAnalyze}>Analyze to enable</button>,
      bad: Boolean(failed(mapping)),
      code: failed(mapping)?.error_code,
    } as const;
  }
  const plays = <span className="num">{clock(pacedLength(duration_sec, map, pacing, surface))}</span>;
  if (surface === "youtube" && longPauses(map).length === 0) {
    return { state: "ready", text: <>No long pauses detected. At {speed} it plays in {plays}</> } as const;
  }
  return {
    state: "ready",
    text: surface === "youtube" ? <>Skips long pauses. Plays in {plays}</> : <>Shortens every pause. Plays in {plays}</>,
    note: map.music_analyzed ? undefined : "Timed from the words alone, so chanting and music may be skipped too.",
    action: map.music_analyzed ? undefined : <button className="btn sm" onClick={onAnalyze}>Analyze the sound</button>,
  } as const;
}

/** Direction A: pacing is a control on the player. One switch, four presets, then the files. */
export function PaceDeck(props: PaceProps) {
  const { video, surface, live, onLive, onPreset, onTune, onStop, onUpload } = props;
  const now = liveState(props);
  const preset = presetOf(video.effective_pacing);
  return (
    <section className="pace" aria-label="Pacing">
      <div className="pace-row">
        <div className="pace-live">
          {now.state === "ready" ? (
            <SwitchRow label="Natural Pace" hint={now.text} checked={live} onChange={onLive} />
          ) : (
            <p>
              <b>Natural Pace</b>
              <span className={now.state === "unknown" && now.bad ? "bad" : "quiet"} role={now.state === "unknown" && now.bad ? "alert" : undefined}>
                {now.text}
              </span>
            </p>
          )}
          {now.state === "unknown" && now.code && NEEDS_FILE.includes(now.code) ? (
            <button className="btn sm" onClick={onUpload}>Upload the file</button>
          ) : (
            (now.state === "unknown" || now.state === "ready") && now.action
          )}
          {now.state === "off" && <button className="btn sm" onClick={onUpload}>Upload the file</button>}
          {now.state === "mapping" && <Running job={now.job} connected={props.connected} onStop={onStop} />}
        </div>
        <div className="pace-tune">
          <div className="seg presets" role="group" aria-label="Pacing preset">
            {PRESETS.map(({ id, label }) => (
              <button key={id} type="button" aria-pressed={preset === id} onClick={() => onPreset(id)}>{label}</button>
            ))}
          </div>
          <Tip text="Tune pacing" side="top">
            <button type="button" className="btn sm tune" onClick={onTune}>
              <SlidersHorizontal size={16} strokeWidth={1.75} aria-hidden />
              <span>Tune pacing</span>
            </button>
          </Tip>
        </div>
        {surface !== "post" && now.state === "ready" && now.note && <p className="quiet pace-note">{now.note}</p>}
      </div>
      <div className="pace-files">
        <File {...props} kind="pace_mp4" />
        <File {...props} kind="car_m4a" />
      </div>
    </section>
  );
}

function Running({ job, connected, onStop }: { job: RenderJob; connected: boolean; onStop: (job: RenderJob) => void }) {
  return (
    <>
      {job.status === "running" && <span className="num">{job.progress}%</span>}
      <button className="btn sm" aria-label={`Stop: ${job.label}`} onClick={() => onStop(job)}>Stop</button>
      <div className="prog" role="progressbar" aria-label={connected ? job.label : "Reconnecting"} aria-valuenow={job.progress} aria-valuemin={0} aria-valuemax={100}>
        <i style={{ transform: `scaleX(${job.progress / 100})` }} />
      </div>
    </>
  );
}

const FILES = {
  pace_mp4: { name: "Faster video", render: "Render Faster MP4" },
  car_m4a: { name: "Car audio", render: "Render Car Audio" },
} as const;

/** One file Lucid can make: not made, waiting, being made, failed, or ready. */
function File(props: PaceProps & { kind: "pace_mp4" | "car_m4a" }) {
  const { kind, video, connected, playing, onPlay, onRender, onStop, onUpload } = props;
  const { name, render } = FILES[kind];
  const job = newest(video, kind);
  const file = kind === "pace_mp4" ? video.paced_mp4 : video.car_m4a;
  const problem = failed(job);
  if (job && isActive(job)) {
    return (
      <div className="pace-file" role="status">
        <p>
          <b>{name}</b>
          <span className="quiet">
            {!connected ? "Reconnecting" : job.status === "queued" ? "Waiting for the other render" : timeLeft(job.eta_sec)}
          </span>
        </p>
        <Running job={job} connected={connected} onStop={onStop} />
      </div>
    );
  }
  if (problem) {
    const act = {
      storage_full: <Link className="btn sm" to="/app/settings#storage">Open Storage</Link>,
      needs_upload: <button className="btn sm" onClick={onUpload}>Upload the file</button>,
    }[problem.error_code ?? ""];
    return (
      <div className="pace-file" role="alert">
        <p><b>{name}</b><span className="bad">{problem.error_message}</span></p>
        {act ?? <button className="btn sm" onClick={() => onRender(kind)}>Try again</button>}
      </div>
    );
  }
  return (
    <div className="pace-file">
      <p><b>{name}</b><span className="quiet">{file ? <Facts file={file} /> : <Estimate video={video} />}</span></p>
      {!file && <button className="btn sm" onClick={() => onRender(kind)}>{render}</button>}
      {file && kind === "pace_mp4" && <Versions playing={playing} onPlay={onPlay} />}
      {file && kind === "car_m4a" && <Link className="btn sm" to={`/app/car?episode=${file.id}`}>Open Car Listen</Link>}
      {file && kind === "pace_mp4" && <Save file={file} name={name} />}
    </div>
  );
}

export const Versions = ({ playing, onPlay }: Pick<PaceProps, "playing" | "onPlay">) => (
  <div className="seg versions" role="group" aria-label="Version to play">
    <button type="button" aria-pressed={playing === "original"} onClick={() => onPlay("original")}>Original</button>
    <button type="button" aria-pressed={playing === "faster"} onClick={() => onPlay("faster")}>Faster</button>
  </div>
);
const Facts = ({ file }: { file: Rendered }) => (
  <span className="num facts"><span>{clock(file.duration_ms / 1000)}</span><span>{size(file.size_bytes)}</span></span>
);
const Estimate = ({ video }: { video: PacedVideo }) =>
  video.silence_map ? (
    <>About <span className="num">{clock(pacedLength(video.duration_sec, video.silence_map, video.effective_pacing))}</span></>
  ) : (
    <>At {video.effective_pacing.speech_speed}x, pauses shortened</>
  );
const Save = ({ file, name }: { file: Rendered; name: string }) => (
  <Tip text="Download" side="top">
    <a className="icbtn" href={`/api/artifacts/${file.id}/stream`} download aria-label={`Download the ${name.toLowerCase()}`}>
      <Download size={18} strokeWidth={1.75} aria-hidden />
    </a>
  </Tip>
);

/** Direction B: every version of the talk is a row, with its length. Picking a row plays it. */
export function PaceShelf(props: PaceProps) {
  const { video, surface, live, playing, onLive, onPlay, onTune, onPreset, onRender } = props;
  const now = liveState(props);
  const { paced_mp4: mp4, car_m4a: car, silence_map: map, effective_pacing: pacing } = video;
  const on = playing === "faster" ? "faster" : live && now.state === "ready" ? "live" : "original";
  const about = clock(pacedLength(video.duration_sec, map, pacing));
  const pick = (id: string) => {
    onPlay(id === "faster" ? "faster" : "original");
    if (id !== "faster") onLive(id === "live");
  };
  const rows = [
    { id: "original", name: "Original", detail: surface === "file" ? "The file as it was recorded" : "As the speaker recorded it", length: clock(video.duration_sec), can: true },
    {
      id: "live", name: "Natural Pace", can: now.state === "ready",
      detail: now.state !== "ready" ? now.text : surface === "youtube" ? "Skips long pauses" : "Shortens every pause",
      length: now.state === "ready" ? clock(pacedLength(video.duration_sec, map, pacing, surface)) : "",
      act: now.state === "unknown" && now.action,
    },
    {
      id: "faster", name: "Faster video", can: Boolean(mp4), detail: mp4 ? size(mp4.size_bytes) : "An MP4 to keep",
      length: mp4 ? clock(mp4.duration_ms / 1000) : about,
      act: mp4 ? <Save file={mp4} name="faster video" /> : <button className="btn sm" onClick={() => onRender("pace_mp4")}>Render Faster MP4</button>,
    },
    {
      id: "car", name: "Car audio", can: false, detail: car ? "In your podcast feed" : "For the drive, and your podcast app",
      length: car ? clock(car.duration_ms / 1000) : about,
      act: car ? <Link className="btn sm" to="/app/car">Open Car Listen</Link> : <button className="btn sm" onClick={() => onRender("car_m4a")}>Render Car Audio</button>,
    },
  ];
  return (
    <section className="pace shelf" aria-label="Pacing">
      <div className="shelf-head">
        <div className="seg presets" role="group" aria-label="Pacing preset">
          {PRESETS.map(({ id, label }) => (
            <button key={id} type="button" aria-pressed={presetOf(pacing) === id} onClick={() => onPreset(id)}>{label}</button>
          ))}
        </div>
        <button type="button" className="btn sm" onClick={onTune}>Tune pacing</button>
      </div>
      <ul>
        {rows.map((row) => (
          <li key={row.id} className={on === row.id ? "on" : ""}>
            <label>
              {row.id !== "car" && (
                <input type="radio" name="version" checked={on === row.id} disabled={!row.can} onChange={() => pick(row.id)} />
              )}
              <span><b>{row.name}</b><span className="quiet">{row.detail}</span></span>
            </label>
            <span className="num">{row.length}</span>
            <span className="shelf-act">{row.act}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
