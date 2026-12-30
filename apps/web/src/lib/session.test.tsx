import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { SessionProvider, useSession } from "./session";

const offline = vi.hoisted(() => ({ wipeOffline: vi.fn(async () => {}), keepFor: vi.fn(async () => {}) }));
vi.mock("./offline-audio", () => offline);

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

test.each([
  ["no connection", () => Promise.reject(new TypeError("Failed to fetch")), "offline"],
  ["signed out", async () => Response.json(null), "out"],
  ["a refused session", async () => Response.json({ detail: { code: "signed_out", message: "Sign in." } }, { status: 401 }), "error"],
  ["a broken server", async () => new Response("", { status: 502 }), "error"],
])("%s opens as its own state", async (_name, reply, status) => {
  vi.spyOn(globalThis, "fetch").mockImplementationOnce(reply);
  render(<SessionProvider><Probe /></SessionProvider>);
  await vi.waitFor(() => expect(screen.getByTestId("status").textContent).toBe(status));
});

test("signing out empties this device, but not when the server didn't hear it", async () => {
  vi.spyOn(globalThis, "fetch")
    .mockResolvedValueOnce(Response.json(userSession))
    .mockRejectedValueOnce(new TypeError("Failed to fetch"))
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  offline.wipeOffline.mockClear();
  let signOut!: () => Promise<void>;
  const Take = () => ((signOut = useSession().signOut), null);
  render(<SessionProvider><Probe /><Take /></SessionProvider>);
  await vi.waitFor(() => expect(screen.getByTestId("status").textContent).toBe("in"));
  await expect(signOut()).rejects.toThrow("Can't reach Lucid");
  expect(offline.wipeOffline).not.toHaveBeenCalled();
  expect(screen.getByTestId("status").textContent).toBe("in");
  await act(() => signOut());
  expect(offline.wipeOffline).toHaveBeenCalledOnce();
  expect(screen.getByTestId("status").textContent).toBe("out");
});

test("the app opens only when the last person's episodes are off this device", async () => {
  let emptied!: () => void;
  offline.keepFor.mockImplementationOnce(() => new Promise<void>((resolve) => { emptied = resolve; }));
  vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(Response.json(userSession));
  render(<SessionProvider><Probe /></SessionProvider>);
  await vi.waitFor(() => expect(emptied).toBeDefined());
  expect(screen.getByTestId("status").textContent).toBe("loading");
  await act(async () => emptied());
  expect(screen.getByTestId("status").textContent).toBe("in");
});

test("the app stays closed when clearing the previous account's offline episodes fails", async () => {
  offline.keepFor.mockRejectedValueOnce(new Error("disk"));
  vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(Response.json(userSession));
  const Protected = () => (useSession().state.status === "in" ? <div>Previous episodes</div> : null);
  render(<SessionProvider><Probe /><Protected /></SessionProvider>);
  await vi.waitFor(() => expect(screen.getByTestId("status").textContent).toBe("error"));
  expect(screen.queryByText("Previous episodes")).toBeNull();
});
