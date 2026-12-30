import type { PasskeyOptions, Session } from "@lucid/shared-types";
import { KeyRound } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Navigate, useSearchParams } from "react-router-dom";
import { Brand } from "../components/Brand";
import { ThemeToggle } from "../components/ThemeToggle";
import { REPO_URL } from "../config";
import { api, messageOf } from "../lib/api";
import { useSession } from "../lib/session";
import { getPasskeyAssertion, isWebAuthnSupported } from "../lib/webauthn";

/** Only paths inside the app, never another site's address. */
export function safeNext(next: string | null): string {
  return next && /^\/app(?:[/?]|$)/.test(next) ? next : "/app";
}

export default function Login() {
  const { state, accept } = useSession();
  const [params] = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const alert = error ?? (state.status === "error" ? state.message : null);
  useEffect(() => {
    document.title = "Sign in to Lucid";
  }, []);

  if (state.status === "in") return <Navigate to={safeNext(params.get("next"))} replace />;

  async function run(signIn: () => Promise<Session>) {
    setBusy(true);
    setError(null);
    try {
      await accept(await signIn());
    } catch (problem) {
      // The browser's own window was closed: nothing went wrong.
      if ((problem as Error).name !== "NotAllowedError") setError(messageOf(problem));
    } finally {
      setBusy(false);
    }
  }

  const withPassword = (event: FormEvent) => {
    event.preventDefault();
    void run(() => api("POST", "/auth/login", { email, password }));
  };
  const withPasskey = () =>
    run(async () => {
      const options = await api<PasskeyOptions>("POST", "/auth/passkey/login/options");
      const credential = await getPasskeyAssertion(options.public_key);
      return api("POST", "/auth/passkey/login/verify", { challenge_id: options.challenge_id, credential });
    });

  return (
    <div className="login">
      <header className="top"><Brand /><ThemeToggle /></header>
      <main>
        <h1>Sign in</h1>
        <p className="quiet">
          Lucid is invite-only. You can also{" "}
          <a className="lnk" href={REPO_URL} target="_blank" rel="noopener noreferrer">host it yourself</a>, free under
          the MIT licence.
        </p>
        <form onSubmit={withPassword}>
          <label htmlFor="email">Email</label>
          <input
            id="email" className="inp" type="email" autoComplete="username" required
            value={email} onChange={(event) => setEmail(event.target.value)}
          />
          <label htmlFor="password">Password</label>
          <input
            id="password" className="inp" type="password" autoComplete="current-password" required
            value={password} onChange={(event) => setPassword(event.target.value)}
          />
          {alert && <p className="bad" role="alert">{alert}</p>}
          <button className="cta" disabled={busy}>{busy ? "Signing in" : "Sign in"}</button>
        </form>
        {isWebAuthnSupported() && (
          <button className="btn" disabled={busy} onClick={withPasskey}>
            <KeyRound size={18} strokeWidth={1.75} aria-hidden /> Use a passkey
          </button>
        )}
      </main>
    </div>
  );
}
