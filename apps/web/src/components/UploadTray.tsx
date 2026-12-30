import { useRef } from "react";
import { UPLOAD_TYPES } from "../config";
import { useUploads } from "../lib/upload-state";

const percent = (sent: number, size: number) => Math.floor((sent / size) * 100);

/** Shows an upload on every signed-in page, and how to carry on with one that was interrupted. */
export function UploadTray() {
  const { state, resume, finish, stop, discard } = useUploads();
  const file = useRef<HTMLInputElement>(null);
  if (state.phase === "idle") return null;

  if (state.phase === "sending" || state.phase === "finishing") {
    const done = state.phase === "sending" ? percent(state.sent, state.size) : 100;
    return (
      <div className="msg tray">
        <span className="msg-text">
          {state.phase === "sending" ? <>Uploading {state.name}</> : <>Checking {state.name}</>}
        </span>
        <span className="num">{done}%</span>
        {state.phase === "sending" && <button className="btn sm" onClick={stop}>Stop</button>}
        <div className="prog" role="progressbar" aria-label={`Uploading ${state.name}`} aria-valuenow={done} aria-valuemin={0} aria-valuemax={100}>
          <i style={{ transform: `scaleX(${done / 100})` }} />
        </div>
      </div>
    );
  }
  if (state.phase === "failed") {
    return (
      <div className="msg tray" role="alert">
        <span className="msg-text">{state.name} wasn't added. {state.problem}</span>
        <button className="btn sm" onClick={discard}>Close</button>
      </div>
    );
  }
  const { saved, sent, problem } = state;
  const complete = sent >= saved.size;
  const reads = saved.read || !saved.videoId;
  return (
    <div className="msg tray" role="status">
      <span className="msg-text">
        {problem ? `${problem} ` : ""}
        {complete
          ? `${saved.name} is uploaded and ready to ${reads ? "read" : "add"}.`
          : `${saved.name} is ${percent(sent, saved.size)}% uploaded. Choose the same file to carry on from there.`}
      </span>
      {complete ? (
        <button className="btn sm" onClick={finish}>{reads ? "Read it" : "Add it"}</button>
      ) : (
        <button className="btn sm" onClick={() => file.current!.click()}>Choose file</button>
      )}
      <button className="btn sm" onClick={discard}>Discard</button>
      <input
        ref={file}
        type="file"
        accept={UPLOAD_TYPES}
        hidden
        aria-label={`Choose ${saved.name} again`}
        onChange={(event) => {
          const chosen = event.target.files?.[0];
          if (chosen) resume(chosen);
          event.target.value = "";
        }}
      />
    </div>
  );
}
