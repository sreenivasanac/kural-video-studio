import type { Session } from "@lucid/shared-types";
import { createContext, use, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, messageOf, setCsrfToken, SIGNED_OUT } from "./api";

type State = { status: "loading" } | { status: "out" } | { status: "in"; user: Session["user"] } | { status: "error"; message: string };

const Context = createContext<{ state: State; accept: (session: Session) => void; signOut: () => Promise<void> } | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ status: "loading" });
  const accept = useCallback((session: Session) => {
    setCsrfToken(session.csrf_token);
    setState({ status: "in", user: session.user });
  }, []);
  const signOut = useCallback(async () => {
    await api("POST", "/auth/logout");
    setState({ status: "out" });
  }, []);

  useEffect(() => {
    api<Session | null>("GET", "/auth/session").then(
      (session) => (session ? accept(session) : setState({ status: "out" })),
      (error) => setState({ status: "error", message: messageOf(error) }),
    );
    const ended = () => setState({ status: "out" });
    window.addEventListener(SIGNED_OUT, ended);
    return () => window.removeEventListener(SIGNED_OUT, ended);
  }, [accept]);

  const value = useMemo(() => ({ state, accept, signOut }), [state, accept, signOut]);
  return <Context value={value}>{children}</Context>;
}

export function useSession() {
  const value = use(Context);
  if (!value) throw new Error("useSession needs SessionProvider");
  return value;
}
