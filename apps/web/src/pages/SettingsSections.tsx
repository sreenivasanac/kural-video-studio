import { Dialog, Drawer, Select, SwitchRow, Text } from "@lucid/companion-ui";
import type { Engine, Feed, Lang, Limits, Pacing, Preset, Prompts as Instructions, Storage } from "@lucid/shared-types";
import { TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useId, useState, type FormEvent, type ReactNode } from "react";
import { ENGINES } from "../components/ModelPicker";
import { PacingFields } from "../components/PacingFields";
import { api, messageOf } from "../lib/api";
import { useModels } from "../lib/models";
import { MODULES, setModules, useModules } from "../lib/modules";
import { size } from "../lib/pace";
import { useToast } from "../lib/toast";
import { LANGUAGES } from "../lib/video";

export function Section({ id, title, intro, children }: { id: string; title: string; intro?: ReactNode; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`}>{title}</h2>
      {intro && <p className="quiet">{intro}</p>}
      {children}
    </section>
  );
}

function useGet<T>(path: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(
    () => api<T>("GET", path).then((next) => (setData(next), setError(null)), (problem) => setError(messageOf(problem))),
    [path],
  );
  useEffect(() => void reload(), [reload]);
  return { data, error, reload };
}
/** What a section shows before its data, or instead of it. */
function Wait({ error, reload, rows }: { error: string | null; reload: () => void; rows: number }) {
  return error ? (
    <div className="msg" role="alert"><span className="msg-text">{error}</span><button className="btn sm" onClick={reload}>Try again</button></div>
  ) : (
    <div className="skeleton" role="status" aria-label="Loading">{Array.from({ length: rows }, (_, i) => <span key={i} />)}</div>
  );
}

export function PacingDefaults() {
  const { settings, error, reload, save } = useModels();
  const [draft, setDraft] = useState<Pacing | null>(null);
  const notify = useToast();
  const value = draft ?? settings?.pacing;
  const commit = (change: Partial<Pacing>) =>
    save({ pacing: { ...value!, ...change } }).then(
      () => (setDraft(null), notify("Pacing saved")),
      (problem) => (setDraft(null), notify(messageOf(problem))),
    );
  return (
    <Section id="pacing" title="Pacing" intro="Used for every talk, unless its channel or the video itself has its own.">
      {!value ? <Wait error={error} reload={reload} rows={4} /> : <PacingFields value={value} onChange={setDraft} onCommit={commit} />}
    </Section>
  );
}

const NEW: Preset = { id: "new", name: "", handle: "", native_lang: null, keyterms: [], pacing: null, focus: "", model_id: null, engine: null };

export function ChannelPresets({ editing: start }: { editing?: string }) {
  const { data, error, reload } = useGet<Preset[]>("/presets");
  const [editing, setEditing] = useState<string | null>(start ?? null);
  const [removing, setRemoving] = useState<Preset | null>(null);
  const notify = useToast();
  const current = data?.find((preset) => preset.id === editing);
  return (
    <Section id="channels" title="Channel presets" intro="Settings Lucid applies by itself when a video comes from that channel.">
      {!data ? <Wait error={error} reload={reload} rows={3} /> : (
        <ul className="dl">
          {data.map((preset) => (
            <li key={preset.id}>
              <span><b><Text lang={preset.native_lang ?? null}>{preset.name}</Text></b><span className="quiet">{preset.handle}</span></span>
              <span className="row-acts">
                <button className="btn sm" aria-label={`Remove the preset ${preset.name}`} onClick={() => setRemoving(preset)}>Remove</button>
                <button className="btn sm" aria-label={`Edit the preset ${preset.name}`} onClick={() => setEditing(preset.id)}>Edit</button>
              </span>
            </li>
          ))}
        </ul>
      )}
      {data?.length === 0 && <p>None yet. Add one for a channel you watch often.</p>}
      {data && <button className="btn" onClick={() => setEditing("new")}>Add channel preset</button>}
      {data && (editing === "new" || current) && (
        <PresetForm
          key={editing}
          preset={current ?? NEW}
          onClose={() => setEditing(null)}
          onSaved={() => (setEditing(null), notify("Preset saved"), void reload())}
        />
      )}
      <Dialog
        open={Boolean(removing)}
        onClose={() => setRemoving(null)}
        title="Remove this preset?"
        description="Videos from this channel go back to your defaults. Files already rendered stay as they are."
      >
        <div className="dialog-acts">
          <button className="btn" onClick={() => setRemoving(null)}>Keep it</button>
          <button
            className="cta"
            onClick={() => api("DELETE", `/presets/${removing!.id}`).then(() => (setRemoving(null), notify("Preset removed"), void reload()), (problem) => notify(messageOf(problem)))}
          >
            Remove preset
          </button>
        </div>
      </Dialog>
    </Section>
  );
}

function PresetForm({ preset, onClose, onSaved }: { preset: Preset; onClose: () => void; onSaved: () => void }) {
  const id = useId();
  const [draft, setDraft] = useState(preset);
  const [terms, setTerms] = useState(preset.keyterms.join(", "));
  const [problem, setProblem] = useState<string | null>(null);
  const { models, settings } = useModels();
  const writers = models.filter((model) => model.kind !== "voice" && (model.available || model.id === draft.model_id));
  const put = (change: Partial<Preset>) => setDraft((now) => ({ ...now, ...change }));
  // Only what was changed is kept, so the rest goes on following the defaults.
  const own = Object.fromEntries(Object.entries(draft.pacing ?? {}).filter(([, value]) => value !== null)) as Partial<Pacing>;
  const pacing = settings && { ...settings.pacing, ...own };
  const pace = (next: Pacing) => {
    const changed = Object.entries(next).filter(([key, value]) => value !== pacing![key as keyof Pacing]);
    put({ pacing: { ...own, ...Object.fromEntries(changed) } });
  };
  async function save(event: FormEvent) {
    event.preventDefault();
    const { id: presetId, ...body } = { ...draft, keyterms: terms.split(",").map((term) => term.trim()).filter(Boolean) };
    try {
      await (presetId === "new" ? api("POST", "/presets", body) : api("PATCH", `/presets/${presetId}`, body));
      onSaved();
    } catch (failure) {
      setProblem(messageOf(failure));
    }
  }
  return (
    <Drawer
      open
      onClose={onClose}
      title={preset.id === "new" ? "Add channel preset" : "Edit channel preset"}
      foot={
        <>
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="cta" form={id} disabled={!draft.handle.trim()}>Save preset</button>
        </>
      }
    >
      <form id={id} className="preset-form" onSubmit={save}>
        {problem && <p className="bad" role="alert">{problem}</p>}
        <div className="stack">
          <label className="lbl" htmlFor={`${id}-handle`}>Channel</label>
          <input id={`${id}-handle`} className="inp" autoCapitalize="off" spellCheck={false} maxLength={100} placeholder="@vedantany" value={draft.handle} onChange={(event) => put({ handle: event.target.value })} />
        </div>
        <div className="stack">
          <label className="lbl" htmlFor={`${id}-name`}>Name</label>
          <input id={`${id}-name`} className="inp" maxLength={100} placeholder="Vedanta talks" value={draft.name} onChange={(event) => put({ name: event.target.value })} />
        </div>
        <div className="stack">
          <span className="lbl">Language mixed into the talks</span>
          <Select
            label="Language mixed into the talks"
            value={draft.native_lang ?? "none"}
            options={[{ value: "none", label: "None" }, ...LANGUAGES]}
            onChange={(lang) => put({ native_lang: lang === "none" ? null : (lang as Lang) })}
          />
        </div>
        <div className="stack">
          <label className="lbl" htmlFor={`${id}-terms`}>Names and terms to spell right</label>
          <textarea id={`${id}-terms`} className="inp area" rows={2} placeholder="Tiruppavai, Ramanuja, drashta" value={terms} onChange={(event) => setTerms(event.target.value)} />
        </div>
        <div className="stack">
          <span className="lbl">Get the words from</span>
          <Select
            label="Get the words from"
            value={draft.engine ?? "auto"}
            options={ENGINES}
            onChange={(engine) => put({ engine: engine === "auto" ? null : (engine as Engine) })}
          />
        </div>
        <div className="stack">
          <span className="lbl">Model that writes the insights</span>
          <Select
            label="Model that writes the insights"
            value={draft.model_id ?? "default"}
            options={[{ value: "default", label: "Your default model" }, ...writers.map((model) => ({ value: model.id, label: model.label }))]}
            onChange={(model) => put({ model_id: model === "default" ? null : model })}
          />
        </div>
        <SwitchRow
          label="Its own pacing"
          hint="What you don't change here follows your defaults"
          checked={Boolean(draft.pacing)}
          onChange={(own) => put({ pacing: own ? (preset.pacing ?? {}) : null })}
        />
        {draft.pacing && pacing && <PacingFields value={pacing} onChange={pace} />}
        <div className="stack">
          <label className="lbl" htmlFor={`${id}-focus`}>What insights should focus on</label>
          <textarea id={`${id}-focus`} className="inp area" rows={3} maxLength={300} value={draft.focus} onChange={(event) => put({ focus: event.target.value })} />
        </div>
      </form>
    </Drawer>
  );
}

const PROMPTS = [
  { key: "insights", label: "Insights", hint: "Example: Name the verse each idea comes from." },
  { key: "summary", label: "Summary", hint: "Example: Keep it under six sentences." },
  { key: "comments", label: "Comments", hint: "Example: Leave out jokes and greetings." },
] as const;

export function Prompts() {
  const { settings, error, reload, save: put } = useModels();
  const [draft, setDraft] = useState<Instructions | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const id = useId();
  const notify = useToast();
  const now = draft ?? settings?.prompts;
  async function save(event: FormEvent) {
    event.preventDefault();
    try {
      await put({ prompts: draft });
      setDraft(null);
      setProblem(null);
      notify("Instructions saved. They apply to what Lucid writes next.");
    } catch (failure) {
      setProblem(messageOf(failure));
    }
  }
  return (
    <Section id="prompts" title="Your instructions" intro="Added to what Lucid already asks the model. Leave one empty to use Lucid's own.">
      {!now ? <Wait error={error} reload={reload} rows={4} /> : (
        <form className="stack prompts" onSubmit={save}>
          {PROMPTS.map(({ key, label, hint }) => (
            <div className="stack" key={key}>
              <label className="lbl" htmlFor={`${id}-${key}`}>{label}</label>
              <textarea id={`${id}-${key}`} className="inp area" rows={3} maxLength={600} placeholder={hint} value={now[key]} onChange={(event) => setDraft({ ...now, [key]: event.target.value })} />
            </div>
          ))}
          {problem && <p className="bad" role="alert">{problem}</p>}
          <button className="btn" disabled={!draft}>Save instructions</button>
        </form>
      )}
    </Section>
  );
}

const LIMITS = [
  { key: "confirm_micro_usd", label: "Ask me before a step over" },
  { key: "per_job_micro_usd", label: "Never spend more on one video than" },
  { key: "monthly_micro_usd", label: "Stop for the month at" },
] as const;

export function CostLimits() {
  const { settings, error, reload, save: put } = useModels();
  const [draft, setDraft] = useState<Record<string, string>>({});
  const id = useId();
  const notify = useToast();
  if (!settings) return <Section id="limits" title="Limits"><Wait error={error} reload={reload} rows={3} /></Section>;
  const shown = (key: keyof Limits) => draft[key] ?? (settings.limits[key] / 1e6).toFixed(2);
  const problem = (key: keyof Limits) => {
    const amount = Number(shown(key));
    if (!shown(key).trim() || !Number.isFinite(amount) || amount < 0) return "Enter an amount in dollars.";
    const most = settings.ceilings?.[key];
    if (most !== undefined && amount * 1e6 > most) return `This server allows up to $${(most / 1e6).toFixed(2)}.`;
    return null;
  };
  const wrong = LIMITS.some(({ key }) => problem(key));
  async function save(event: FormEvent) {
    event.preventDefault();
    const micro = (key: keyof Limits) => Math.round(Number(shown(key)) * 1e6);
    const limits = { confirm_micro_usd: micro("confirm_micro_usd"), per_job_micro_usd: micro("per_job_micro_usd"), monthly_micro_usd: micro("monthly_micro_usd") };
    await put({ limits }).then(() => (setDraft({}), notify("Limits saved")), (failure) => notify(messageOf(failure)));
  }
  return (
    <Section id="limits" title="Limits">
      <form className="limits" onSubmit={save} noValidate>
        {LIMITS.map(({ key, label }) => (
          <div key={key} className="limit">
            <label htmlFor={`${id}-${key}`}>{label}</label>
            <span className="money">
              <span aria-hidden>$</span>
              <input
                id={`${id}-${key}`}
                className="inp num"
                inputMode="decimal"
                aria-invalid={problem(key) ? true : undefined}
                aria-describedby={problem(key) ? `${id}-${key}-bad` : undefined}
                value={shown(key)}
                onChange={(event) => setDraft({ ...draft, [key]: event.target.value })}
              />
            </span>
            {problem(key) && <p className="bad" id={`${id}-${key}-bad`} role="alert">{problem(key)}</p>}
          </div>
        ))}
        <button className="btn" disabled={wrong || !Object.keys(draft).length}>Save limits</button>
      </form>
    </Section>
  );
}

export function Modules() {
  const on = useModules();
  const { save } = useModels();
  const notify = useToast();
  return (
    <Section id="modules" title="Show on this device">
      <div className="rows-switch">
        {MODULES.map(({ key, label }) => (
          <SwitchRow key={key} label={label} checked={on[key]} onChange={(next) => setModules({ ...on, [key]: next })} />
        ))}
      </div>
      <button className="btn" onClick={() => save({ modules: on }).then(() => notify("New devices will start like this one"), (problem) => notify(messageOf(problem)))}>
        Start new devices like this one
      </button>
    </Section>
  );
}

export function PodcastFeed({ replacing = false }: { replacing?: boolean }) {
  const { data, error, reload } = useGet<Feed>("/rss");
  const [asking, setAsking] = useState(replacing);
  const notify = useToast();
  async function copy() {
    await navigator.clipboard.writeText(data!.feed_url!).then(
      () => notify("Podcast link copied"),
      () => notify("Your browser blocked copying. Select the link instead."),
    );
  }
  return (
    <Section id="podcast" title="Podcast feed" intro={data?.available === false ? undefined : "Your car audio in any podcast app. Anyone with this link can listen."}>
      {!data ? <Wait error={error} reload={reload} rows={2} /> : data.available ? (
        <>
          <code className="token feed">{data.feed_url}</code>
          <div className="row-acts">
            <button className="btn" onClick={copy}>Copy link</button>
            <button className="btn" onClick={() => setAsking(true)}>Replace link</button>
          </div>
        </>
      ) : (
        <p>{data.reason}</p>
      )}
      <Dialog
        open={asking}
        onClose={() => setAsking(false)}
        title="Replace the podcast link?"
        description="The old link stops working at once, for the feed and every episode in it. You will need to add the new link to your podcast app."
      >
        <div className="dialog-acts">
          <button className="btn" onClick={() => setAsking(false)}>Keep it</button>
          <button className="cta" onClick={() => api<Feed>("POST", "/rss/rotate").then(() => (setAsking(false), notify("New link ready to copy"), void reload()), (problem) => notify(messageOf(problem)))}>
            Replace link
          </button>
        </div>
      </Dialog>
    </Section>
  );
}

export function StorageSection() {
  const { data, error, reload } = useGet<Storage>("/settings/storage");
  const [busy, setBusy] = useState(false);
  const notify = useToast();
  async function run(action: () => Promise<unknown>, done: string) {
    setBusy(true);
    await action().then(() => (notify(done), reload()), (problem) => notify(messageOf(problem)));
    setBusy(false);
  }
  if (!data) return <Section id="storage" title="Storage"><Wait error={error} reload={reload} rows={4} /></Section>;
  const parts = [
    { key: "up", label: "Your uploads", hint: "Kept until you delete the video", bytes: data.upload_bytes },
    { key: "pin", label: "Podcast episodes", hint: "Kept until you remove them below", bytes: data.pinned_bytes },
    { key: "cache", label: "Files Lucid can make again", hint: "Oldest go first when space runs low", bytes: data.evictable_bytes },
  ];
  return (
    <Section id="storage" title="Storage">
      <p><span className="num big">{size(data.used_bytes)}</span> of {size(data.max_bytes)}</p>
      <div className="meter" role="img" aria-label={parts.map((part) => `${part.label} ${size(part.bytes)}`).join(", ")}>
        {parts.filter((part) => part.bytes > 0).map((part) => <i key={part.key} className={part.key} style={{ width: `${(part.bytes / data.max_bytes) * 100}%` }} />)}
      </div>
      {data.pinned_warn && (
        <div className="msg warn" role="status">
          <TriangleAlert size={18} strokeWidth={1.75} aria-hidden />
          <span className="msg-text">Uploads and podcast episodes nearly fill your storage. Remove some episodes to make room for new files.</span>
        </div>
      )}
      <ul className="dl legend">
        {parts.map((part) => (
          <li key={part.key}>
            <span><b><i className={part.key} />{part.label}</b><span className="quiet">{part.hint}</span></span>
            <span className="num">{size(part.bytes)}</span>
          </li>
        ))}
      </ul>
      <button className="btn" disabled={busy || data.evictable_bytes === 0} onClick={() => run(() => api("POST", "/settings/storage/purge"), `${size(data.evictable_bytes)} cleared`)}>
        Purge unpinned cache
      </button>
      <p className="quiet">
        This server has <span className="num">{size(data.disk_free_bytes)}</span> free. Lucid stops making files at <span className="num">{size(data.disk_floor_bytes)}</span>.
      </p>
      {data.pinned.length > 0 && (
        <>
          <h3>Podcast episodes</h3>
          <ul className="dl">
            {data.pinned.map((episode) => (
              <li key={episode.id}>
                <span><b><Text lang={episode.native_lang}>{episode.title}</Text></b><span className="quiet num">{size(episode.size_bytes)}</span></span>
                <button className="btn sm" aria-label={`Unpin ${episode.title}`} disabled={busy} onClick={() => run(() => api("PATCH", `/artifacts/${episode.id}`, { pinned: false }), "Removed from your podcast feed")}>Unpin</button>
              </li>
            ))}
          </ul>
        </>
      )}
    </Section>
  );
}
