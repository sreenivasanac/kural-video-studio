import { Dialog, Select } from "@lucid/companion-ui";
import { ChevronLeft, ChevronRight } from "lucide-react";
import type { NewToken, Passkey, PasskeyOptions, Provider, Token, VoiceProvider } from "@lucid/shared-types";
import { Fragment, useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { api, messageOf } from "../lib/api";
import { useModels } from "../lib/models";
import { dollars } from "../lib/money";
import { useSession } from "../lib/session";
import { setTheme, useTheme, type Theme } from "../lib/theme";
import { useToast } from "../lib/toast";
import { createPasskeyCredential, isWebAuthnSupported } from "../lib/webauthn";
import { ChannelPresets, CostLimits, Modules, PacingDefaults, PodcastFeed, Prompts, Section, StorageSection } from "./SettingsPhase2";

const PROVIDERS: Record<string, { name: string; use: string }> = {
  gemini: { name: "Gemini", use: "Reads YouTube links and writes insights" },
  anthropic: { name: "Anthropic", use: "Writes insights with Claude" },
  openai: { name: "OpenAI", use: "Writes insights with GPT" },
  sarvam: { name: "Sarvam AI", use: "Transcribes Indian languages, and a main voice for Accent Dub" },
  youtube: { name: "YouTube Data API", use: "Loads viewer comments" },
  fish: { name: "Fish Audio", use: "A main voice for Accent Dub" },
  elevenlabs: { name: "ElevenLabs", use: "An optional voice for Accent Dub" },
  cartesia: { name: "Cartesia", use: "An optional voice for Accent Dub" },
};
const THEMES: { value: Theme; label: string }[] = [
  { value: "dark", label: "Dark" },
  { value: "light", label: "Light" },
];
const SCOPES = [
  { value: "read", label: "Read only" },
  { value: "write", label: "Read and write" },
] as const;
const LIFETIMES = [
  { value: "30", label: "30 days" },
  { value: "90", label: "90 days" },
  { value: "365", label: "1 year" },
] as const;

const day = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

/** Fetch a list, and fetch it again after a change. */
function useList<T>(path: string) {
  const [items, setItems] = useState<T[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(
    () => api<T[]>("GET", path).then((list) => (setItems(list), setError(null)), (problem) => setError(messageOf(problem))),
    [path],
  );
  useEffect(() => void reload(), [reload]);
  return { items, error, reload };
}

/** Each group is a screen of its own. The address holds the open section (#storage), so links to one keep working. */
const GROUPS = [
  { id: "general", label: "General", sections: ["look", "modules", "account"] },
  { id: "listening", label: "Listening", sections: ["pacing", "channels", "podcast"] },
  { id: "writing", label: "Writing", sections: ["models", "prompts"] },
  { id: "access", label: "Keys and sign-in", sections: ["keys", "voices", "passkeys", "tokens"] },
  { id: "usage", label: "Spending", sections: ["spending", "limits"] },
  { id: "files", label: "Storage", sections: ["storage"] },
];
const TITLES: Record<string, string> = {
  look: "Appearance", modules: "Show on this device", account: "Account", pacing: "Pacing", channels: "Channel presets",
  podcast: "Podcast feed", models: "Models", prompts: "Your instructions", keys: "Your keys", voices: "Accent Dub voice",
  passkeys: "Passkeys", tokens: "Access tokens", spending: "Spending this month", limits: "Limits", storage: "Storage",
};

export default function Settings({ layout = "groups", editing, replacing }: {
  layout?: "groups" | "index";
  editing?: string;
  replacing?: boolean;
}) {
  const hash = useLocation().hash.slice(1);
  const asked = GROUPS.find((group) => group.id === hash || group.sections.includes(hash));
  const group = asked ?? GROUPS[0]!;
  useEffect(() => {
    document.title = "Settings, Lucid";
  }, []);
  const body = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // The sections above the one asked for grow as their data arrives, so follow it until the person scrolls.
    const section = hash && document.getElementById(hash);
    if (!section) return;
    const watch = new ResizeObserver(() => section.scrollIntoView());
    const stop = () => watch.disconnect();
    watch.observe(body.current!);
    const events = ["wheel", "touchstart", "pointerdown", "keydown"] as const;
    events.forEach((event) => window.addEventListener(event, stop, { once: true, passive: true }));
    return () => {
      stop();
      events.forEach((event) => window.removeEventListener(event, stop));
    };
  }, [hash]);

  const screens: Record<string, ReactNode> = {
    look: <Look />, modules: <Modules />, account: <Account />,
    pacing: <PacingDefaults />, channels: <ChannelPresets editing={editing} />, podcast: <PodcastFeed replacing={replacing} />,
    models: <Models />, prompts: <Prompts />,
    keys: <Keys />, voices: <Voices />, passkeys: <Passkeys />, tokens: <Tokens />,
    spending: <Spending />, limits: <CostLimits />, storage: <StorageSection />,
  };
  const draw = (ids: string[]) => ids.map((id) => <Fragment key={id}>{screens[id]}</Fragment>);

  if (layout === "index") {
    return (
      <main className="settings hub hub-index">
        <nav aria-label="Settings sections">
          <ul>{GROUPS.flatMap((one) => one.sections).map((id) => <li key={id}><a href={`#${id}`}>{TITLES[id]}</a></li>)}</ul>
        </nav>
        <div className="hub-body" ref={body}><h1>Settings</h1>{draw(GROUPS.flatMap((one) => one.sections))}</div>
      </main>
    );
  }
  return (
    <main className={`settings hub ${asked ? "hub-open" : ""}`}>
      <nav aria-label="Settings">
        <h1>Settings</h1>
        <ul>
          {GROUPS.map((one) => (
            <li key={one.id}>
              <Link to={`#${one.id}`} aria-current={one === group ? "page" : undefined}>
                {one.label}<ChevronRight size={18} strokeWidth={1.75} aria-hidden />
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <div className="hub-body" key={group.id} ref={body}>
        <Link className="hub-back" to="/app/settings"><ChevronLeft size={18} strokeWidth={1.75} aria-hidden /> Settings</Link>
        <h1 className="hub-title">{group.label}</h1>
        {draw(group.sections)}
      </div>
    </main>
  );
}

function Look() {
  const theme = useTheme();
  return (
    <Section id="look" title="Appearance">
      <div className="seg seg-fit" role="group" aria-label="Appearance">
        {THEMES.map(({ value, label }) => (
          <button key={value} type="button" aria-pressed={theme === value} onClick={() => setTheme(value)}>{label}</button>
        ))}
      </div>
    </Section>
  );
}

function Account() {
  const { state, signOut } = useSession();
  const notify = useToast();
  return (
    <Section id="account" title="Account" intro={state.status === "in" ? `Signed in as ${state.user.email}` : undefined}>
      <button className="btn" onClick={() => signOut().catch((problem) => notify(messageOf(problem)))}>Sign out</button>
    </Section>
  );
}

function Spending() {
  const { settings, error } = useModels();
  return (
    <Section id="spending" title="Spending this month">
      {error && <p className="bad" role="alert">{error}</p>}
      {settings && (
        <>
          <p><span className="num big">{dollars(settings.spent_micro_usd)}</span> of {dollars(settings.cap_micro_usd)}</p>
          <div className="prog" role="progressbar" aria-label="Share of the monthly limit used" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(100, Math.round((settings.spent_micro_usd / settings.cap_micro_usd) * 100))}>
            <i style={{ transform: `scaleX(${Math.min(1, settings.spent_micro_usd / settings.cap_micro_usd)})` }} />
          </div>
        </>
      )}
    </Section>
  );
}

function Models() {
  const { models, settings, error, pick } = useModels();
  const notify = useToast();
  const writers = models.filter((model) => model.kind !== "voice" && model.available);
  const chosen = settings?.default_model ?? "";
  const options = writers.map((model) => ({ value: model.id, label: model.label }));
  if (chosen && !options.some((option) => option.value === chosen)) {
    const name = models.find((model) => model.id === chosen)?.label ?? chosen.split(":")[1];
    options.unshift({ value: chosen, label: `${name} (not available)` });
  }
  return (
    <Section id="models" title="Models" intro="Used for new videos. You can pick another one for any video.">
      {error && <p className="bad" role="alert">{error}</p>}
      {settings && (
        <Select
          label="Default model"
          value={chosen}
          options={options}
          onChange={(id) => pick(id).then(() => notify("Default model saved"), (problem) => notify(messageOf(problem)))}
        />
      )}
      <ul className="dl">
        {models.filter((model) => model.kind !== "voice" && !model.available).map((model) => (
          <li key={model.id}><span><b>{model.label}</b><span className="quiet">{model.reason}</span></span></li>
        ))}
      </ul>
    </Section>
  );
}

function Keys() {
  const { items, error, reload } = useList<Provider>("/settings/providers");
  const { reload: reloadModels } = useModels();
  const [editing, setEditing] = useState<string | null>(null);
  const [key, setKey] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const notify = useToast();
  const refresh = () => Promise.all([reload(), reloadModels()]);

  function edit(provider: string | null) {
    setEditing(provider);
    setKey("");
    setProblem(null);
  }
  async function save(event: FormEvent) {
    event.preventDefault();
    try {
      await api("PUT", `/settings/providers/${editing}`, { key: key.trim() });
      edit(null);
      notify("Key saved");
      await refresh();
    } catch (failure) {
      setProblem(messageOf(failure));
    }
  }
  async function remove(provider: string) {
    try {
      await api("DELETE", `/settings/providers/${provider}`);
      notify("Key removed");
      await refresh();
    } catch (failure) {
      notify(messageOf(failure));
    }
  }

  return (
    <Section id="keys" title="Your keys" intro="Encrypted on this server and never shown again. Your key is used before the server's own.">
      {error && <p className="bad" role="alert">{error}</p>}
      <ul className="dl">
        {items?.map(({ provider, source, key_hint }) => {
          const { name, use } = PROVIDERS[provider] ?? { name: provider, use: "" };
          return (
            <li key={provider}>
              <span>
                <b>{name}</b>
                <span className="quiet">
                  {source === "saved" ? <>Your key ending <span className="num">{key_hint?.replace("…", "")}</span></> : source === "server" ? "Using this server's key" : use}
                </span>
              </span>
              {editing === provider ? (
                <form className="key-form" onSubmit={save}>
                  <input
                    className="inp"
                    type="password"
                    autoComplete="off"
                    autoFocus
                    aria-label={`${name} key`}
                    placeholder="Paste the key"
                    value={key}
                    onChange={(event) => setKey(event.target.value)}
                  />
                  <button className="btn sm" disabled={key.trim().length < 8}>Save</button>
                  <button type="button" className="btn sm" onClick={() => edit(null)}>Cancel</button>
                  {problem && <p className="bad" role="alert">{problem}</p>}
                </form>
              ) : (
                <span className="row-acts">
                  {source === "saved" && (
                    <button className="btn sm" aria-label={`Remove your ${name} key`} onClick={() => remove(provider)}>Remove</button>
                  )}
                  <button className="btn sm" aria-label={source === "saved" ? `Replace your ${name} key` : `Add key for ${name}`} onClick={() => edit(provider)}>
                    {source === "saved" ? "Replace" : "Add key"}
                  </button>
                </span>
              )}
            </li>
          );
        })}
      </ul>
    </Section>
  );
}

function Voices() {
  const { models, settings, reload } = useModels();
  const notify = useToast();
  const voices = models.filter((model) => model.kind === "voice");
  async function choose(voice: VoiceProvider) {
    try {
      await api("PATCH", "/settings", { voice_provider: voice });
      await reload();
      notify("Voice saved for later");
    } catch (problem) {
      notify(messageOf(problem));
    }
  }
  return (
    <Section id="voices" title="Accent Dub voice" intro="Accent Dub isn't available yet. Pick the voice Lucid should use when it is.">
      <div className="opts" role="group" aria-label="Accent Dub voice">
        {voices.filter((voice) => voice.primary).map((voice) => (
          <button
            key={voice.id}
            type="button"
            className="opt"
            aria-pressed={settings?.voice_provider === voice.id}
            onClick={() => choose(voice.id as VoiceProvider)}
          >
            <span><b>{voice.label}</b><span>{voice.has_key ? "Key ready" : "Needs a key"}</span></span>
          </button>
        ))}
      </div>
      <p className="quiet">
        Also planned, with your own key: {voices.filter((voice) => !voice.primary).map((voice) => voice.label).join(", ")}.
      </p>
    </Section>
  );
}

function Passkeys() {
  const { items, error, reload } = useList<Passkey>("/auth/passkeys");
  const [problem, setProblem] = useState<string | null>(null);
  const notify = useToast();
  async function add() {
    setProblem(null);
    try {
      const options = await api<PasskeyOptions>("POST", "/auth/passkey/register/options");
      const credential = await createPasskeyCredential(options.public_key);
      const label = /iPhone|iPad|Android|Mac|Windows|Linux/.exec(navigator.userAgent)?.[0] ?? "Passkey";
      await api("POST", "/auth/passkey/register/verify", { challenge_id: options.challenge_id, credential, label });
      notify("Passkey added");
      await reload();
    } catch (failure) {
      if ((failure as Error).name === "InvalidStateError") setProblem("This device already has a passkey for Lucid.");
      else if ((failure as Error).name !== "NotAllowedError") setProblem(messageOf(failure));
    }
  }
  async function remove(id: string) {
    await api("DELETE", `/auth/passkeys/${id}`).then(reload, (failure) => notify(messageOf(failure)));
  }
  return (
    <Section id="passkeys" title="Passkeys" intro="Sign in with your fingerprint, face or screen lock.">
      {(problem ?? error) && <p className="bad" role="alert">{problem ?? error}</p>}
      <ul className="dl">
        {items?.map((passkey) => (
          <li key={passkey.id}>
            <span><b>{passkey.label}</b><span className="quiet">Added {day(passkey.created_at)}</span></span>
            <button className="btn sm" aria-label={`Remove passkey ${passkey.label}`} onClick={() => remove(passkey.id)}>Remove</button>
          </li>
        ))}
      </ul>
      {isWebAuthnSupported() ? (
        <button className="btn" onClick={add}>Add a passkey</button>
      ) : (
        <p className="quiet">This browser doesn't support passkeys.</p>
      )}
    </Section>
  );
}

function Tokens() {
  const { items, error, reload } = useList<Token>("/auth/tokens");
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [scope, setScope] = useState<"read" | "write">("read");
  const [days, setDays] = useState<"30" | "90" | "365">("90");
  const [made, setMade] = useState<NewToken | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const notify = useToast();

  function close() {
    setOpen(false);
    setMade(null);
    setName("");
    setProblem(null);
  }
  async function create(event: FormEvent) {
    event.preventDefault();
    try {
      setMade(
        await api<NewToken>("POST", "/auth/tokens", {
          name: name.trim(), scopes: scope === "write" ? ["read", "write"] : ["read"], expires_in_days: Number(days),
        }),
      );
      await reload();
    } catch (failure) {
      setProblem(messageOf(failure));
    }
  }
  async function copy() {
    await navigator.clipboard.writeText(made!.token).then(
      () => notify("Token copied"),
      () => notify("Your browser blocked copying. Select the token instead."),
    );
  }
  async function revoke(id: string) {
    await api("DELETE", `/auth/tokens/${id}`).then(reload, (failure) => notify(messageOf(failure)));
  }

  return (
    <Section id="tokens" title="Access tokens" intro="For scripts and other tools that use Lucid as you.">
      {error && <p className="bad" role="alert">{error}</p>}
      <ul className="dl">
        {items?.map((token) => (
          <li key={token.id}>
            <span>
              <b>{token.name}</b>
              <span className="quiet">
                {token.scopes.includes("write") ? "Read and write" : "Read only"}, until {day(token.expires_at)}
              </span>
            </span>
            <button className="btn sm" aria-label={`Revoke token ${token.name}`} onClick={() => revoke(token.id)}>Revoke</button>
          </li>
        ))}
      </ul>
      <button className="btn" onClick={() => setOpen(true)}>Create a token</button>
      <Dialog
        open={open}
        onClose={close}
        title={made ? "Copy your token" : "Create a token"}
        description={made ? "This is the only time Lucid shows it." : undefined}
      >
        {made ? (
          <div className="stack">
            <code className="token">{made.token}</code>
            <div className="dialog-acts">
              <button className="btn" onClick={close}>Close</button>
              <button className="cta" onClick={copy}>Copy token</button>
            </div>
          </div>
        ) : (
          <form className="stack" onSubmit={create}>
            <label className="lbl" htmlFor="token-name">Name</label>
            <input id="token-name" className="inp" maxLength={60} required placeholder="Laptop script" value={name} onChange={(event) => setName(event.target.value)} />
            <div className="selects">
              <Select label="Access" value={scope} options={SCOPES} onChange={setScope} />
              <Select label="Works for" value={days} options={LIFETIMES} onChange={setDays} />
            </div>
            {problem && <p className="bad" role="alert">{problem}</p>}
            <div className="dialog-acts">
              <button type="button" className="btn" onClick={close}>Cancel</button>
              <button className="cta" disabled={!name.trim()}>Create</button>
            </div>
          </form>
        )}
      </Dialog>
    </Section>
  );
}
