import type { Video } from "@lucid/shared-types";
import { act, renderHook } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { useVideo } from "./video";

const answers: Record<string, (video: Video) => void> = {};
vi.mock("./api", async (original) => ({
  ...(await original<typeof import("./api")>()),
  api: (_method: string, path: string) => new Promise((resolve) => (answers[path] = resolve)),
}));
vi.mock("./jobs", () => ({ isActive: () => false, useJobs: () => ({ byVideo: {}, renders: {}, resynced: 0 }) }));

test("a late answer for the previous video doesn't blank the one on screen", async () => {
  const { result, rerender } = renderHook(({ id }) => useVideo(id), { initialProps: { id: "a" } });
  rerender({ id: "b" });
  await act(async () => answers["/videos/b"]({ id: "b" } as Video));
  expect(result.current.video?.id).toBe("b");
  await act(async () => answers["/videos/a"]({ id: "a" } as Video));
  expect(result.current.video?.id).toBe("b");
});
