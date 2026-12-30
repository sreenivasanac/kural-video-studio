import { render } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { LivePlan } from "./live-pace";
import { YouTubePlayer } from "./player";

test("YouTube is only asked for a speed it has said it offers", async () => {
  let rate = 1;
  const setPlaybackRate = vi.fn((speed: number) => void (rate = speed));
  let offered: number[] = [];
  const target = {
    getAvailablePlaybackRates: () => offered, getPlaybackRate: () => rate, getCurrentTime: () => 0, setPlaybackRate, seekTo: () => {},
  };
  let send: Record<string, (event: { data: number; target: unknown }) => void> = {};
  window.YT = {
    Player: class {
      constructor(_frame: unknown, { events }: { events: Record<string, (event: { data: number; target: unknown }) => void> }) {
        send = events;
        events.onReady!({ data: 0, target });
      }
    } as never,
  };
  // Worked out before this player was there to ask.
  const plan: LivePlan = { speech: 1.35, pause: 2.5, cuts: [], music: [], jumpFrom: 0 };
  render(<YouTubePlayer videoId="x" title="A talk" ref={null} plan={plan} onTime={() => {}} />);
  await vi.waitFor(() => expect(send.onStateChange).toBeTruthy());
  expect(setPlaybackRate).not.toHaveBeenCalled(); // it hasn't said yet
  offered = [1, 1.5];
  send.onStateChange!({ data: 1, target });
  expect(setPlaybackRate.mock.calls).toEqual([[1.5]]);
});
