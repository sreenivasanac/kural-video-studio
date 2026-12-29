import { useId, useState, type FormEvent } from "react";

/** Ask for insights about something in particular, or simply for a fresh version. */
export function TuneForm({ ready, onRun }: { ready: boolean; onRun: (focus: string) => void }) {
  const id = useId();
  const [focus, setFocus] = useState("");
  function submit(event: FormEvent) {
    event.preventDefault();
    onRun(focus.trim());
  }
  return (
    <form className="stack" onSubmit={submit}>
      <label className="lbl" htmlFor={id}>What should Lucid look for?</label>
      <textarea
        id={id}
        className="inp area"
        rows={3}
        maxLength={300}
        placeholder="Only the practical advice, or every Tamil term explained"
        value={focus}
        onChange={(event) => setFocus(event.target.value)}
      />
      <p className="quiet">Leave it empty for a fresh version. The model you picked writes it.</p>
      <button className="btn" disabled={!ready}>Write new insights</button>
    </form>
  );
}
