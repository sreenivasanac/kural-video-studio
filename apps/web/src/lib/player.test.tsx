import { render } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { LivePlan } from "./live-pace";
import { YouTubePlayer } from "./player";

test("YouTube is only asked for a speed it has said it offers", async () => {
  const setPlaybackRate = vi.fn();
  const target = {
    getAvailablePlaybackRates: () => [1, 1.5], getPlaybackRate: () => 1, getCurrentTime: () => 0, setPlaybackRate,
  };
  window.YT = {
    Player: class {
      constructor(_frame: unknown, { events }: { events: Record<string, (event: { data: number; target: unknown }) => void> }) {
        events.onReady!({ data: 0, target });
      }
    } as never,
  };
  // Worked out before this player was there to ask.
  const plan: LivePlan = { speech: 1.35, pause: 2.5, cuts: [], music: [], jumpFrom: 0 };
  render(<YouTubePlayer videoId="x" title="A talk" ref={null} plan={plan} onTime={() => {}} />);
  await vi.waitFor(() => expect(setPlaybackRate).toHaveBeenCalled());
  expect(setPlaybackRate.mock.calls).toEqual([[1.5]]);
});
