import type { Session } from "@lucid/shared-types";
import { createContext, use, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ApiError, messageOf, setCsrfToken, SIGNED_OUT } from "./api";
import { keepFor, wipeOffline } from "./offline-audio";

type State =
  | { status: "loading" }
  | { status: "out" }
  | { status: "in"; user: Session["user"] }
  /** Lucid can't be reached, so nobody knows whether the session still stands. Never the answer to a real "signed out". */
  | { status: "offline" }
  | { status: "error"; message: string };

/** On a weak signal, stop asking and open what is saved. */
const PATIENCE_MS = 8000;

const Context = createContext<{ state: State; accept: (session: Session) => Promise<void>; signOut: () => Promise<void> } | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ status: "loading" });
  const settled = useRef(false);
  const accept = useCallback(async (session: Session) => {
    settled.current = true;
    setCsrfToken(session.csrf_token);
    // Before the app opens: Car Listen shows whatever is saved on this device, whoever saved it.
    try {
      await keepFor(session.user.id);
    } catch {
      setState({
        status: "error",
        message: "Lucid couldn't clear the previous account's saved episodes on this device. Try again.",
      });
      return;
    }
    setState({ status: "in", user: session.user });
  }, []);
  const signOut = useCallback(async () => {
    await api("POST", "/auth/logout");
    try {
      await wipeOffline();
    } finally {
      settled.current = true;
      setState({ status: "out" });
    }
  }, []);

  useEffect(() => {
    let active = true;
    api<Session | null>("GET", "/auth/session", undefined, AbortSignal.timeout(PATIENCE_MS)).then(
      (session) => {
        if (!active || settled.current) return;
        if (session) void accept(session);
        else setState({ status: "out" });
      },
      (error) => {
        if (!active || settled.current) return;
        const offline = error instanceof ApiError && error.code === "offline";
        setState(offline ? { status: "offline" } : { status: "error", message: messageOf(error) });
      },
    );
    const ended = () => {
      settled.current = true;
      setState({ status: "out" });
    };
    window.addEventListener(SIGNED_OUT, ended);
    return () => {
      active = false;
      window.removeEventListener(SIGNED_OUT, ended);
    };
  }, [accept]);

  const value = useMemo(() => ({ state, accept, signOut }), [state, accept, signOut]);
  return <Context value={value}>{children}</Context>;
}

export function useSession() {
  const value = use(Context);
  if (!value) throw new Error("useSession needs SessionProvider");
  return value;
}
