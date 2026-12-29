import { createContext, use, useCallback, useRef, useState, type ReactNode } from "react";

const Context = createContext<(message: string) => void>(() => {});
const SHOWN_MS = 3500;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState("");
  const [on, setOn] = useState(false);
  const timer = useRef(0);
  const show = useCallback((text: string) => {
    clearTimeout(timer.current);
    setMessage(text);
    setOn(true);
    timer.current = window.setTimeout(() => setOn(false), SHOWN_MS);
  }, []);
  return (
    <Context value={show}>
      {children}
      <div className={on ? "toast on" : "toast"} role="status">{message}</div>
    </Context>
  );
}

export const useToast = () => use(Context);
