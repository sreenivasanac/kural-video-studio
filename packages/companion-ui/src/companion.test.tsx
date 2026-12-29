import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import fc from "fast-check";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cited } from "./Ask";
import { clock, matches, runs } from "./text";
import { Companion, DEFAULT_VIEW, TipProvider, type CompanionProps, type View } from "./index";

afterEach(cleanup);

const base: Omit<CompanionProps, "view" | "onView"> = {
  nativeLang: "ta",
  insights: {
    state: "ready",
    data: {
      groups: [
        {
          heading: "Cattle",
          points: [
            {
              spans: [
                { text: "The verse opens with ", kind: "plain" },
                { text: "கற்றுக் கறவை", kind: "quote" },
                { text: ", read as ", kind: "plain" },
                { text: "the Lord's qualities", kind: "key" },
              ],
              start: 65,
              question: "What do the herds stand for?",
            },
            { spans: [{ text: "Calves drink first.", kind: "plain" }], start: 97, question: "Who drinks first?" },
          ],
        },
      ],
    },
  },
  summary: {
    state: "ready",
    data: { tldr: "A verse about waking a friend.", summary: [{ start: 3725, text: "The end." }], chapters: [] },
  },
  comments: { state: "message", message: "Comments aren't available for X videos." },
  transcript: {
    state: "ready",
    data: { segments: [{ start: 0, end: 9 }, { start: 10, end: 20 }], lines: ["Good morning all", "கறவை means cows"] },
  },
  onSeek: () => {},
  currentSec: 0,
  share: { title: "Talk", url: "https://youtu.be/x" },
  notify: () => {},
  tune: () => null,
};

function show(props: Partial<CompanionProps> = {}, view: Partial<View> = {}) {
  function Page() {
    const [state, setState] = useState<View>({ ...DEFAULT_VIEW, ...view });
    return (
      <TipProvider>
        <Companion {...base} {...props} view={state} onView={(change) => setState({ ...state, ...change })} />
      </TipProvider>
    );
  }
  return render(<Page />);
}

describe("clock", () => {
  it("formats hours only when needed", () => {
    expect([0, 65, 3725].map(clock)).toEqual(["0:00", "1:05", "1:02:05"]);
  });
});

describe("runs", () => {
  it("labels each script, and lets the talk decide between Hindi and Sanskrit", () => {
    expect(runs("the द्रष्टा sees கறவை", "sa")).toEqual([
      { text: "the " },
      { text: "द्रष्टा", lang: "sa" },
      { text: " sees " },
      { text: "கறவை", lang: "ta" },
    ]);
    expect(runs("यह", "hi")).toEqual([{ text: "यह", lang: "hi" }]);
    expect(runs("கறவை द्रष्टा", "ta").map((r) => r.lang)).toEqual(["ta", "sa"]);
  });

  it("never loses or reorders text", () => {
    const letter = fc.constantFrom("a", " ", ".", "க", "ா", "्", "ष", "7", "\n", "é", "😀");
    fc.assert(
      fc.property(fc.string({ unit: letter }), (text) => runs(text, "sa").map((r) => r.text).join("") === text),
    );
  });
});

it("finds every match without overlapping", () => {
  expect(matches("Moo moo MOO", "moo")).toEqual([[0, 3], [4, 7], [8, 11]]);
  expect(matches("aaaa", "aa")).toEqual([[0, 2], [2, 4]]);
  expect(matches("text", "  ")).toEqual([]);
});

it("turns only known citations into seek targets", () => {
  const answer = { answer: "Cows [1:05], maybe [9:99].", citations: [{ sec: 65, label: "1:05", snippet: "" }] };
  expect(cited(answer)).toEqual(["Cows ", 65, ", maybe ", "[9:99]", "."]);
});

describe("Companion", () => {
  it("marks key phrases and Tamil quotes", () => {
    show();
    expect(screen.getByText("the Lord's qualities").closest("mark")).not.toBeNull();
    const quote = screen.getByText("கற்றுக் கறவை");
    expect(quote.getAttribute("lang")).toBe("ta");
    expect(quote.closest(".q")).not.toBeNull();
  });

  it("switches format and length with the dropdowns", async () => {
    const user = userEvent.setup();
    show();
    expect(screen.queryByText("What do the herds stand for?")).toBeNull();
    await user.click(screen.getByRole("combobox", { name: "Format" }));
    await user.click(await screen.findByRole("option", { name: "Q&A" }));
    expect(screen.getByText("What do the herds stand for?").tagName).toBe("DT");
    expect(screen.getByText("Calves drink first.")).toBeTruthy();
    await user.click(screen.getByRole("combobox", { name: "Length" }));
    await user.click(await screen.findByRole("option", { name: "Concise" }));
    expect(screen.queryByText("Calves drink first.")).toBeNull();
  });

  it("seeks from a timestamp, and shows plain text when it can't", async () => {
    const onSeek = vi.fn();
    const { unmount } = show({ onSeek });
    await userEvent.click(screen.getByRole("button", { name: "Play from 1:05" }));
    expect(onSeek).toHaveBeenCalledWith(65);
    unmount();
    show({ onSeek: null });
    expect(screen.queryByRole("button", { name: /Play from/ })).toBeNull();
    expect(screen.getByText("1:05")).toBeTruthy();
  });

  it("moves through the tabs with the arrow keys", async () => {
    show();
    const user = userEvent.setup();
    await user.click(screen.getByRole("tab", { name: "Insights" }));
    await user.keyboard("{ArrowRight}");
    await waitFor(() => expect(screen.getByRole("tab", { name: "Summary" }).getAttribute("aria-selected")).toBe("true"));
    expect(screen.getByText("A verse about waking a friend.")).toBeTruthy();
    expect(screen.getByRole("button", { name: /1:02:05/ })).toBeTruthy();
  });

  it("explains missing comments", () => {
    show({}, { tab: "comments" });
    expect(screen.getByRole("status").textContent).toContain("Comments aren't available for X videos");
  });

  it("filters the transcript and highlights what was found", async () => {
    show({}, { tab: "transcript" });
    await userEvent.type(screen.getByRole("searchbox"), "COWS");
    expect(screen.queryByText("Good morning all")).toBeNull();
    expect(screen.getByText("cows").className).toBe("found");
  });

  it("offers scripts only for Indian-language talks", () => {
    const { unmount } = show({}, { tab: "transcript" });
    expect(within(screen.getByRole("group", { name: "Script" })).getAllByRole("button")).toHaveLength(4);
    unmount();
    show({ nativeLang: null }, { tab: "transcript" });
    expect(screen.queryByRole("group", { name: "Script" })).toBeNull();
  });

  it("copies what is on screen", async () => {
    const user = userEvent.setup();
    show({}, { format: "qa", depth: "concise" });
    await user.click(screen.getByRole("button", { name: "Copy this tab" }));
    expect(await navigator.clipboard.readText()).toBe(
      "Cattle\nQ: What do the herds stand for?\nA: The verse opens with கற்றுக் கறவை, read as the Lord's qualities (1:05)",
    );
  });

  it("shows an answer with a working citation, and keeps the question after an error", async () => {
    const onSeek = vi.fn();
    const ask = vi
      .fn()
      .mockRejectedValueOnce(new Error("Your Gemini quota is used up."))
      .mockResolvedValueOnce({ answer: "The calves [1:37].", citations: [{ sec: 97, label: "1:37", snippet: "" }] });
    show({ ask, onSeek });
    const box = screen.getByRole("textbox", { name: "Ask about this talk" }) as HTMLInputElement;
    await userEvent.type(box, "Who drinks first?{Enter}");
    expect(await screen.findByText("Your Gemini quota is used up.")).toBeTruthy();
    expect(box.value).toBe("Who drinks first?");
    await userEvent.click(screen.getByRole("button", { name: "Ask" }));
    const answer = (await screen.findByText(/The calves/)).closest(".answer") as HTMLElement;
    await userEvent.click(within(answer).getByRole("button", { name: "Play from 1:37" }));
    expect(onSeek).toHaveBeenCalledWith(97);
  });
});
