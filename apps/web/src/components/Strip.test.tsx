import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { Strip } from "./Strip";

afterEach(cleanup);

const waveform = { source: "audio", bars: Array.from({ length: 10 }, () => ({ level: 5, pause: false })) } as const;
const chapters = [{ start: 0, title: "Opening" }, { start: 50, title: "Middle" }];
const draw = (currentSec: number, onSeek: ((sec: number) => void) | null) =>
  render(<Strip waveform={{ ...waveform, bars: [...waveform.bars] }} chapters={chapters} duration={100} currentSec={currentSec} onSeek={onSeek} />);

test.each([
  ["ArrowRight", 20, 30], ["ArrowLeft", 5, 0], ["PageUp", 20, 80], ["PageDown", 90, 30], ["Home", 40, 0],
  ["End", 40, 99], ["ArrowRight", 95, 99],
])("%s from %i s goes to %i s", (key, from, to) => {
  const onSeek = vi.fn();
  draw(from, onSeek);
  fireEvent.keyDown(screen.getByRole("slider"), { key });
  expect(onSeek).toHaveBeenCalledWith(to);
});

test("says where you are, in words", () => {
  draw(61, () => {});
  const slider = screen.getByRole("slider", { name: "Position in the talk" });
  expect(slider.getAttribute("aria-valuetext")).toBe("1:01, Middle");
  expect(screen.getByRole("button", { name: /Middle/ }).getAttribute("aria-current")).toBe("true");
});

test("is only a picture when the player can't jump", () => {
  draw(0, null);
  expect(screen.queryByRole("slider")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});

test("without the talk's audio it still seeks, but shows no speech or pauses", () => {
  const onSeek = vi.fn();
  const { container } = render(<Strip waveform={null} chapters={chapters} duration={100} currentSec={20} onSeek={onSeek} />);
  expect(container.querySelector("rect")).toBeNull();
  expect(screen.queryByText("Speech")).toBeNull();
  fireEvent.keyDown(screen.getByRole("slider"), { key: "ArrowRight" });
  expect(onSeek).toHaveBeenCalledWith(30);
  expect(screen.getByRole("button", { name: /Middle/ })).toBeTruthy();
});
