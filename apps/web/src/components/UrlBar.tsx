import type { Ingest } from "@lucid/shared-types";
import { Link2, Upload } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { UPLOAD_TYPES } from "../config";
import { api, messageOf } from "../lib/api";
import { useModels } from "../lib/models";
import { usePaid } from "../lib/paid";
import { useUploads } from "../lib/upload-state";

export function UrlBar() {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const paid = usePaid();
  const { engine } = useModels();
  const uploads = useUploads();

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!url.trim()) return setError("Paste the address of a YouTube or X video first.");
    setBusy(true);
    setError(null);
    try {
      const added = await paid((confirmed) =>
        api<Ingest>("POST", "/videos/ingest", {
          // No model: the channel's preset decides, then the default.
          url: url.trim(), engine, confirmed_max_micro_usd: confirmed,
        }),
      );
      if (!added) return;
      setUrl("");
      navigate(`/app/v/${added.video_id}`, { state: { duplicate: added.duplicate } });
    } catch (problem) {
      setError(messageOf(problem));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="urlf" onSubmit={submit} noValidate>
      <div className="urlf-field">
        <Link2 size={18} strokeWidth={1.75} aria-hidden />
        <input
          className="inp"
          inputMode="url"
          aria-label="Paste any YouTube or X URL"
          placeholder="Paste any YouTube or X URL"
          autoComplete="off"
          spellCheck={false}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? "url-error" : undefined}
          value={url}
          onChange={(event) => (setUrl(event.target.value), setError(null))}
        />
        {error && (
          <p className="url-error" id="url-error" role="alert">
            {error} You can also upload the file.
          </p>
        )}
      </div>
      <button className="cta" disabled={busy}>{busy ? "Adding" : "Analyze"}</button>
      <button type="button" className="btn" onClick={() => file.current!.click()}>
        <Upload size={18} strokeWidth={1.75} aria-hidden /> Upload
      </button>
      <input
        ref={file}
        type="file"
        accept={UPLOAD_TYPES}
        hidden
        aria-label="Upload a video or audio file"
        onChange={(event) => {
          const chosen = event.target.files?.[0];
          if (chosen) uploads.start(chosen);
          event.target.value = "";
        }}
      />
    </form>
  );
}
