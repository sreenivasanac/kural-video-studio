import type { Session } from "@lucid/shared-types";
import { createContext, use, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, messageOf, setCsrfToken, SIGNED_OUT } from "./api";

type State = { status: "loading" } | { status: "out" } | { status: "in"; user: Session["user"] } | { status: "error"; message: string };

const Context = createContext<{ state: State; accept: (session: Session) => void; signOut: () => Promise<void> } | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ status: "loading" });
  const settled = useRef(false);
  const accept = useCallback((session: Session) => {
    settled.current = true;
    setCsrfToken(session.csrf_token);
    setState({ status: "in", user: session.user });
  }, []);
  const signOut = useCallback(async () => {
    await api("POST", "/auth/logout");
    settled.current = true;
    setState({ status: "out" });
  }, []);

  useEffect(() => {
    let active = true;
    api<Session | null>("GET", "/auth/session").then(
      (session) => {
        if (!active || settled.current) return;
        if (session) accept(session);
        else setState({ status: "out" });
      },
      (error) => {
        if (!active || settled.current) return;
        setState({ status: "error", message: messageOf(error) });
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
