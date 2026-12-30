import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { UploadTray } from "../components/UploadTray";
import { UploadProvider, useUploads } from "./upload-state";

vi.mock("./models", () => ({ useModels: () => ({ engine: picked }) }));
vi.mock("./paid", () => ({ usePaid: () => paid }));
let picked = "sarvam";
const paid = (run: () => Promise<unknown>) => run();

const file = new File(["0123"], "talk.mp4", { lastModified: 7 });
const upload = { upload_id: "up1", chunk_size_bytes: 4, status: "open", received_chunks: [0], received_bytes: 4 };
let completed: Record<string, unknown>[] = [];

beforeEach(() => {
  localStorage.clear();
  completed = [];
  picked = "sarvam";
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    if (!url.endsWith("/complete")) return new Response(JSON.stringify(upload));
    completed.push(JSON.parse(init.body as string));
    return new Response(JSON.stringify({ video_id: "v1", job_id: "j", duplicate: false }));
  });
});
afterEach(() => (cleanup(), vi.unstubAllGlobals()));

function Start() {
  const { start } = useUploads();
  return (
    <>
      <button onClick={() => start(file)}>Start</button>
      <button onClick={() => start(file, { videoId: "v1" })}>Attach</button>
      <button onClick={() => start(file, { videoId: "v1", read: true })}>Attach and read</button>
    </>
  );
}
const draw = () => render(<MemoryRouter><UploadProvider><Start /><UploadTray /></UploadProvider></MemoryRouter>);

test("the picked listening engine is used for a file", async () => {
  draw();
  await userEvent.click(screen.getByText("Start"));
  await waitFor(() => expect(completed).toMatchObject([{ engine: "sarvam" }]));
});

test("an upload finished after a reload keeps the engine picked at its start", async () => {
  localStorage.setItem("lucid-upload", JSON.stringify({ id: "up1", name: "talk.mp4", size: 4, modified: 7, engine: "gemini" }));
  draw();
  await userEvent.click(await screen.findByRole("button", { name: "Read it" }));
  await waitFor(() => expect(completed).toMatchObject([{ engine: "gemini" }]));
});

test("a file for playing and rendering isn't read, and needs no way to read it", async () => {
  picked = "captions";
  draw();
  await userEvent.click(screen.getByText("Attach"));
  await waitFor(() => expect(completed).toHaveLength(1));
  expect(completed[0]!.read).toBeFalsy();
});

test("what a file was for is remembered through a reload", async () => {
  localStorage.setItem("lucid-upload", JSON.stringify({ id: "up1", name: "talk.mp4", size: 4, modified: 7, videoId: "v1", read: true }));
  draw();
  await userEvent.click(await screen.findByRole("button", { name: "Read it" }));
  await waitFor(() => expect(completed).toMatchObject([{ read: true }]));
  cleanup();
  localStorage.setItem("lucid-upload", JSON.stringify({ id: "up1", name: "talk.mp4", size: 4, modified: 7, videoId: "v1" }));
  draw();
  await userEvent.click(await screen.findByRole("button", { name: "Add it" }));
  await waitFor(() => expect(completed).toHaveLength(2));
  expect(completed[1]!.read).toBeFalsy();
});

test("a file isn't sent when only YouTube captions were asked for", async () => {
  picked = "captions";
  draw();
  await userEvent.click(screen.getByText("Start"));
  expect(await screen.findByText(/Only YouTube videos have captions/)).toBeTruthy();
  expect(localStorage.getItem("lucid-upload")).toBeNull();
  expect(completed).toEqual([]);
});
