import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { ApiError } from "./api";
import { PaidProvider, usePaid } from "./paid";

afterEach(cleanup);

const refusal = (code: string, micro: number) =>
  new ApiError(402, {
    code, message: "", estimated_micro_usd: micro, spent_micro_usd: 14_900_000, cap_micro_usd: 15_000_000,
  } as ApiError["detail"]);

function setUp(run: (confirmed?: number) => Promise<string>) {
  const ended = vi.fn();
  function Page() {
    const paid = usePaid();
    return <button onClick={() => paid(run).then(ended, (error) => ended(String(error)))}>Go</button>;
  }
  render(<PaidProvider><Page /></PaidProvider>);
  return ended;
}

test("asks before a large cost, then repeats with exactly that maximum", async () => {
  const run = vi.fn(async (confirmed?: number) => {
    if (confirmed === undefined) throw refusal("needs_confirmation", 260_000);
    return "done";
  });
  const ended = setUp(run);
  await userEvent.click(screen.getByText("Go"));
  await screen.findByRole("dialog", { name: "Spend about $0.26?" });
  expect(run).toHaveBeenCalledTimes(1);
  await userEvent.click(screen.getByRole("button", { name: "Go ahead" }));
  await vi.waitFor(() => expect(ended).toHaveBeenCalledWith("done"));
  expect(run.mock.calls).toEqual([[undefined], [260_000]]);
});

test("saying no spends nothing", async () => {
  const run = vi.fn(async () => Promise.reject(refusal("needs_confirmation", 260_000)));
  const ended = setUp(run);
  await userEvent.click(screen.getByText("Go"));
  await userEvent.click(await screen.findByRole("button", { name: "Cancel" }));
  await vi.waitFor(() => expect(ended).toHaveBeenCalledWith(null));
  expect(run).toHaveBeenCalledTimes(1);
});

test("the monthly limit can't be clicked through", async () => {
  const run = vi.fn(async () => Promise.reject(refusal("over_cap", 200_000)));
  setUp(run);
  await userEvent.click(screen.getByText("Go"));
  const dialog = await screen.findByRole("dialog", { name: "Monthly limit reached" });
  expect(dialog.textContent).toContain("you have $0.10 left of your $15.00");
  expect(screen.queryByRole("button", { name: "Go ahead" })).toBeNull();
});

test("other errors reach the page", async () => {
  const ended = setUp(async () => Promise.reject(new Error("Broken")));
  await userEvent.click(screen.getByText("Go"));
  await vi.waitFor(() => expect(ended).toHaveBeenCalledWith("Error: Broken"));
});

test("queues concurrent confirmations so both requests resolve", async () => {
  const results: Array<string | null> = [];
  function Dual() {
    const paid = usePaid();
    const run = (label: string, micro: number) =>
      paid(async (confirmed?: number) => {
        if (confirmed === undefined) throw refusal("needs_confirmation", micro);
        return `${label}:${confirmed}`;
      }).then((value) => results.push(value));
    return (
      <button onClick={() => { void run("a", 260_000); void run("b", 310_000); }}>
        Both
      </button>
    );
  }
  render(<PaidProvider><Dual /></PaidProvider>);
  await userEvent.click(screen.getByText("Both"));
  await screen.findByRole("dialog", { name: "Spend about $0.26?" });
  await userEvent.click(screen.getByRole("button", { name: "Go ahead" }));
  await screen.findByRole("dialog", { name: "Spend about $0.31?" });
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await vi.waitFor(() => expect(results).toEqual(["a:260000", null]));
});
