import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { SessionProvider, useSession } from "./session";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const userSession = {
  user: { id: "u1", email: "owner@example.test" },
  csrf_token: "csrf-1",
};

function Probe() {
  const { state, accept, signOut } = useSession();
  return (
    <div>
      <span data-testid="status">{state.status}</span>
      <button onClick={() => accept(userSession)}>Accept</button>
      <button onClick={() => void signOut()}>Out</button>
    </div>
  );
}

test("late startup probe failure does not replace an accepted sign-in", async () => {
  let rejectProbe!: (err: unknown) => void;
  vi.spyOn(globalThis, "fetch").mockImplementationOnce(
    () => new Promise((_, reject) => { rejectProbe = reject; }),
  );
  render(<SessionProvider><Probe /></SessionProvider>);
  await userEvent.click(screen.getByText("Accept"));
  expect(screen.getByTestId("status").textContent).toBe("in");
  rejectProbe(new Error("network down"));
  await Promise.resolve();
  expect(screen.getByTestId("status").textContent).toBe("in");
});

test("late startup probe session does not replace a sign-out", async () => {
  let resolveProbe!: (value: Response) => void;
  vi.spyOn(globalThis, "fetch")
    .mockImplementationOnce(() => new Promise((resolve) => { resolveProbe = resolve; }))
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  render(<SessionProvider><Probe /></SessionProvider>);
  await userEvent.click(screen.getByText("Out"));
  await vi.waitFor(() => expect(screen.getByTestId("status").textContent).toBe("out"));
  resolveProbe(new Response(JSON.stringify(userSession), { status: 200, headers: { "Content-Type": "application/json" } }));
  await Promise.resolve();
  expect(screen.getByTestId("status").textContent).toBe("out");
});
