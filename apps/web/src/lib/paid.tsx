import { Dialog } from "@lucid/companion-ui";
import type { ErrorDetail } from "@lucid/shared-types";
import { createContext, use, useCallback, useState, type ReactNode } from "react";
import { ApiError } from "./api";
import { dollars } from "./money";

type Question = { detail: ErrorDetail; answer: (yes: boolean) => void };

/** Runs a paid request. If the server wants a yes first, asks, then repeats it with that maximum.
 *  Resolves to null when the person says no or the monthly limit is reached. */
export type Paid = <T>(run: (confirmedMax?: number) => Promise<T>) => Promise<T | null>;

const Context = createContext<Paid | null>(null);

export function PaidProvider({ children }: { children: ReactNode }) {
  const [queue, setQueue] = useState<Question[]>([]);

  const paid = useCallback<Paid>(async (run) => {
    let confirmed: number | undefined;
    for (;;) {
      try {
        return await run(confirmed);
      } catch (error) {
        if (!(error instanceof ApiError) || !["needs_confirmation", "over_cap"].includes(error.code)) throw error;
        const { detail } = error;
        const yes = await new Promise<boolean>((resolve) => {
          const entry: Question = {
            detail,
            answer: (ok) => {
              setQueue((items) => items.filter((item) => item !== entry));
              resolve(ok);
            },
          };
          setQueue((items) => [...items, entry]);
        });
        if (!yes || detail.code === "over_cap") return null;
        confirmed = detail.estimated_micro_usd ?? undefined;
      }
    }
  }, []);

  const question = queue[0] ?? null;
  const detail = question?.detail;
  const close = () => question?.answer(false);
  return (
    <Context value={paid}>
      {children}
      <Dialog
        open={question !== null}
        onClose={close}
        title={detail?.code === "over_cap" ? "Monthly limit reached" : `Spend about ${dollars(detail?.estimated_micro_usd ?? 0)}?`}
        description={
          detail?.code === "over_cap"
            ? `This needs about ${dollars(detail.estimated_micro_usd ?? 0)}, and you have ${dollars(Math.max(0, (detail.cap_micro_usd ?? 0) - (detail.spent_micro_usd ?? 0)))} left of your ${dollars(detail.cap_micro_usd ?? 0)} for this month. Pick a cheaper model, or wait for the 1st.`
            : `Lucid asks before anything this size. You have used ${dollars(detail?.spent_micro_usd ?? 0)} of your ${dollars(detail?.cap_micro_usd ?? 0)} for this month.`
        }
      >
        <div className="dialog-acts">
          {detail?.code === "over_cap" ? (
            <button className="cta" onClick={close}>Close</button>
          ) : (
            <>
              <button className="btn" onClick={close}>Cancel</button>
              <button className="cta" onClick={() => question?.answer(true)}>Go ahead</button>
            </>
          )}
        </div>
      </Dialog>
    </Context>
  );
}

export function usePaid(): Paid {
  const value = use(Context);
  if (!value) throw new Error("usePaid needs PaidProvider");
  return value;
}
