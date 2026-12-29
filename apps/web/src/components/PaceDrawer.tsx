import { clock, Drawer, Select } from "@lucid/companion-ui";
import type { Chapter } from "@lucid/shared-types";
import { useEffect, useId, useState } from "react";
import { pacedLength, type PacedVideo, type Pacing, type Surface } from "../lib/pace";
import { PacingFields } from "./PacingFields";

/** Pacing for this one video. Saved as it changes, so the person hears each change in the player. */
export function PaceDrawer({ video, surface, open, onClose, onSave, onReset }: {
  video: PacedVideo;
  surface: Surface;
  open: boolean;
  onClose: () => void;
  onSave: (change: Partial<Pacing> & { focus?: string }) => void;
  onReset: () => void;
}) {
  const id = useId();
  const [draft, setDraft] = useState(video.effective_pacing);
  useEffect(() => setDraft(video.effective_pacing), [video.effective_pacing]);
  const [focus, setFocus] = useState(video.overrides.focus ?? "");
  const changed = Object.keys(video.overrides).length > 0;
  const chapters = video.summary?.chapters ?? [];
  const before = (draft.chapter_end_sec ?? video.duration_sec) - (draft.chapter_start_sec ?? 0);
  const after = pacedLength(video.duration_sec, video.silence_map, draft, "file");
  return (
    <Drawer
      open={open}
      onClose={onClose}
      modal={false}
      title="Tune pacing"
      description={changed ? "Changed for this video only" : `From ${video.based_on}`}
      foot={
        <>
          <button className="btn" disabled={!changed} onClick={onReset}>Reset to default</button>
          <button className="cta" onClick={onClose}>Done</button>
        </>
      }
    >
      <p className="pace-result" aria-live="polite">
        <span className="num">{clock(before)}</span> becomes <b className="num">{clock(after)}</b>
      </p>
      <PacingFields value={draft} onChange={setDraft} onCommit={onSave} />
      {surface === "youtube" && (
        <p className="quiet">
          In YouTube's player, only the speed and pauses over 1.5&nbsp;s change. Files you render use all of these.
        </p>
      )}
      {chapters.length > 1 && <Part chapters={chapters} draft={draft} duration={video.duration_sec} onSave={onSave} />}
      <div className="stack">
        <label className="lbl" htmlFor={id}>What insights should focus on</label>
        <textarea
          id={id}
          className="inp area"
          rows={3}
          maxLength={300}
          placeholder="Explain every Tamil and Sanskrit term"
          value={focus}
          onChange={(event) => setFocus(event.target.value)}
          onBlur={() => onSave({ focus: focus.trim() })}
        />
      </div>
    </Drawer>
  );
}

function Part({ chapters, draft, duration, onSave }: {
  chapters: Chapter[];
  draft: Pacing;
  duration: number;
  onSave: (change: Partial<Pacing>) => void;
}) {
  const start = String(draft.chapter_start_sec ?? chapters[0]!.start);
  const ends = chapters.map((chapter, i) => ({
    value: String(chapters[i + 1]?.start ?? duration), label: chapter.title, start: chapter.start,
  }));
  const end = String(draft.chapter_end_sec ?? duration);
  return (
    <fieldset className="stack part">
      <legend className="lbl">Part to render</legend>
      <Select
        label="From chapter"
        value={start}
        options={chapters.map((chapter) => ({ value: String(chapter.start), label: `From ${clock(chapter.start)} ${chapter.title}` }))}
        onChange={(from) => onSave({ chapter_start_sec: Number(from), ...(Number(end) <= Number(from) && { chapter_end_sec: duration }) })}
      />
      <Select
        label="Through chapter"
        value={end}
        options={ends.filter((option) => option.start >= Number(start)).map(({ value, label }) => ({ value, label: `Through ${clock(Number(value))} ${label}` }))}
        onChange={(until) => onSave({ chapter_end_sec: Number(until) })}
      />
    </fieldset>
  );
}
