import type { Frame, Page } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";
import { DESKTOP, PHONE } from "../playwright.config";
import { expect, test, youtube } from "./base";

const out = process.env.PROOF_DIR ?? "e2e/.data/screens";
mkdirSync(out, { recursive: true });
const row = (page: Page, name: string) => page.locator(".pace li").filter({ hasText: name });
const video = (page: Page) => page.locator(".frame video");

type Sample = { at: number; rate: number };
/** The player's own position and speed, noted on every frame until it passes `until`. */
const watch = (where: Page | Frame, until: number) =>
  where.evaluate((end) => new Promise<Sample[]>((resolve) => {
    const player = document.querySelector("video")!;
    const seen: Sample[] = [];
    const look = () => {
      seen.push({ at: player.currentTime, rate: player.playbackRate });
      if (player.currentTime >= end) resolve(seen);
      else requestAnimationFrame(look);
    };
    look();
  }), until);
/** Every place the position moved further than playing could have moved it. */
const jumps = (seen: Sample[]) => seen.flatMap(({ at }, i) => (i && at - seen[i - 1]!.at > 1 ? [[seen[i - 1]!.at, at]] : []));

test("a file: pauses are found, then played through fast or jumped, and a faster MP4 is made", async ({ page }) => {
  await page.goto("/app/v/unpaced?tab=summary");
  const live = row(page, "Natural Pace");
  await expect(live.getByRole("radio")).toBeDisabled();
  await live.getByRole("button", { name: "Analyze to enable" }).click();
  await expect(live).toContainText("Shortens every pause", { timeout: 20_000 });
  await expect(live.getByRole("radio")).toBeChecked();

  await video(page).evaluate((player: HTMLVideoElement) => { player.currentTime = 7; return player.play(); });
  const seen = await watch(page, 27);
  writeFileSync(`${out}/live-pace-file.json`, JSON.stringify(seen));
  expect(jumps(seen)).toHaveLength(1);
  const [[from, to]] = jumps(seen) as [[number, number]];
  expect(from).toBeGreaterThan(9.1); // the last word ends at 9.1 s (measured from the sound levels)
  expect(to).toBeLessThan(14.35); // the next word starts at 14.35 s
  const speeds = (low: number, high: number) => seen.filter(({ at }) => at > low && at < high).map(({ rate }) => rate);
  expect(Math.max(...speeds(24, 24.8))).toBe(2.5); // and from 24 to 24.8
  expect(new Set(speeds(15, 19))).toEqual(new Set([1.25])); // the speaker takes a breath near 19.5 s
  expect(new Set(speeds(20.5, 23.8))).toEqual(new Set([1.25]));
  expect(new Set(speeds(25, 27))).toEqual(new Set([1.25]));
  expect(await video(page).evaluate((player: HTMLVideoElement) => player.preservesPitch)).toBe(true);

  await row(page, "Original").getByRole("radio").check();
  await expect.poll(() => video(page).evaluate((player: HTMLVideoElement) => player.playbackRate)).toBe(1);
  await page.reload();
  await expect(row(page, "Original").getByRole("radio")).toBeChecked();

  const file = row(page, "Faster video");
  await file.getByRole("button", { name: "Render Faster MP4" }).click();
  await expect(file.getByRole("progressbar")).toBeVisible();
  await expect(file).toContainText("MB", { timeout: 40_000 });
  await file.getByRole("radio").check();
  await expect(video(page)).toHaveAttribute("aria-label", /faster$/);
});

test("the faster video carries on from the same moment, and times stay the talk's own", async ({ page }) => {
  await page.goto("/app/v/paced?tab=summary");
  await page.getByRole("button", { name: /The friend/ }).click();
  await expect.poll(() => video(page).evaluate((player: HTMLVideoElement) => player.currentTime)).toBeGreaterThan(40);
  await video(page).evaluate((player: HTMLVideoElement) => player.pause());
  const before = await video(page).evaluate((player: HTMLVideoElement) => player.currentTime);

  await row(page, "Faster video").getByRole("radio").check();
  await expect(page).toHaveURL(/play=faster/);
  const talk = await (await page.request.get("/api/videos/paced")).json();
  const map = await (await page.request.get(`/api/artifacts/${talk.paced_mp4.id}/time-map`)).json();
  const part = map.segments.find((one: { src_start_ms: number; src_end_ms: number }) => one.src_start_ms <= before * 1000 && before * 1000 <= one.src_end_ms);
  const expected = (part.out_start_ms + (before * 1000 - part.src_start_ms) / part.rate) / 1000;
  await expect.poll(() => video(page).evaluate((player: HTMLVideoElement) => player.currentTime)).toBeCloseTo(expected, 1);
  expect(expected).toBeLessThan(before - 10);
  await expect(page.getByRole("slider", { name: "Position in the talk" })).toHaveAttribute("aria-valuenow", String(Math.round(before)));

  await page.getByRole("button", { name: /The cattle/ }).click();
  await expect(page.getByRole("button", { name: /The cattle/ })).toHaveAttribute("aria-current", "true");
  await video(page).evaluate((player: HTMLVideoElement) => player.pause());
  await row(page, "Original").getByRole("radio").check();
  await expect(page).not.toHaveURL(/play=/);
  await expect.poll(() => video(page).evaluate((player: HTMLVideoElement) => player.currentTime)).toBeGreaterThan(15.9);
  expect(await video(page).evaluate((player: HTMLVideoElement) => player.currentTime)).toBeLessThan(18);
});

test("YouTube: a speed it offers, and long pauses are jumped", async ({ page }) => {
  await page.goto("/app/v/zjkBMFhNj_g?tab=summary");
  const live = row(page, "Natural Pace");
  await expect(live).toContainText("Skips long pauses");
  const player = await youtube(page);
  await page.locator(".rows .row").first().click();
  await expect.poll(player.playing, { timeout: 20_000 }).toBe(true);
  const frame = page.frames().find((one) => one.url().includes("/embed/"))!;
  const seen = await watch(frame, 18);
  writeFileSync(`${out}/live-pace-youtube.json`, JSON.stringify(seen));
  const found = jumps(seen.filter(({ at }) => at > 2));
  expect(found).toHaveLength(1); // 8 to 12 s, and not the short one at 14
  expect(found[0]![0]).toBeGreaterThan(7.9);
  expect(found[0]![1]).toBeLessThan(12.1);
  expect(seen.at(-1)!.rate).toBe(1.25);
  await row(page, "Original").getByRole("radio").check();
  await expect.poll(() => frame.evaluate(() => document.querySelector("video")!.playbackRate)).toBe(1);
});

test("nothing is promised that a player can't do", async ({ page }) => {
  await page.goto("/app/v/R3No-fFeiKs?tab=summary"); // read by Gemini: its times have no gaps
  await expect(row(page, "Natural Pace").getByRole("button", { name: "Analyze to enable" })).toBeVisible();
  await expect(page.locator(".pace")).not.toContainText("Skips long pauses");
  await page.goto("/app/v/on-x?tab=summary");
  await expect(row(page, "Natural Pace")).toContainText("Live pacing isn't available on X embeds");
  await expect(row(page, "Natural Pace").getByRole("button", { name: "Upload the file" })).toBeVisible();
  await expect(row(page, "Faster video").getByRole("button", { name: "Render Faster MP4" })).toBeVisible();
  // The same for a post that was never read. Its length isn't known, so none is shown.
  await page.goto("/app/v/x-blocked?tab=summary");
  await expect(row(page, "Natural Pace")).toContainText("Live pacing isn't available on X embeds");
  await expect(row(page, "Natural Pace").getByRole("button", { name: "Upload the file" })).toBeVisible();
  await expect(row(page, "Faster video").getByRole("button", { name: "Render Faster MP4" })).toBeEnabled();
  await expect(page.locator(".pace")).not.toContainText("0:00");
  await page.goto("/app/v/private");
  await expect(page.getByRole("button", { name: "Delete video" })).toBeVisible();
  await expect(page.locator(".pace")).toHaveCount(0);
});

test.describe("with requests that fail on purpose", () => {
test.use({ allowed: [/ERR_FAILED|507/] });
test("a render waits for the settings on the page, and isn't made without them", async ({ page }) => {
  const talk = await (await page.request.get("/api/videos/unpaced")).json();
  const asked: string[] = [];
  let cut = false;
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route("**/overrides", async (route) => {
    asked.push(route.request().postData()!);
    if (cut) return route.abort();
    if (asked.length === 1) await held;
    return route.fulfill({ json: talk }); // another test uses this one, so nothing really changes
  });
  await page.route("**/pace/render", (route) => (asked.push("render"), route.fulfill({ status: 507, json: { detail: { code: "storage_full", message: "Stopped by the test." } } })));
  await page.goto("/app/v/unpaced?tab=summary");
  await page.getByRole("button", { name: "Tune pacing" }).click();
  const drawer = page.getByRole("dialog", { name: "Tune pacing" });
  const speed = drawer.getByRole("slider", { name: "Speech speed" });
  await speed.focus();
  await page.keyboard.press("ArrowRight");
  await expect.poll(() => asked.length).toBe(1);
  await page.keyboard.press("ArrowRight");
  await drawer.getByRole("button", { name: "Done" }).click();
  await row(page, "Car audio").getByRole("button", { name: /^Render/ }).click();
  await page.waitForTimeout(300);
  expect(asked).toHaveLength(1); // everything waits for the first save
  release();
  await expect(page.getByRole("alert")).toContainText("Stopped by the test.");
  expect(asked).toHaveLength(3);
  expect(asked[2]).toBe("render");

  cut = true;
  await page.getByRole("button", { name: "Vedanta / Tamil Discourse" }).click();
  await expect.poll(() => asked.length).toBe(4);
  await row(page, "Car audio").getByRole("button", { name: /^Render/ }).click();
  await expect.poll(() => asked.length).toBe(5); // it tried to save once more, and stopped there
  await expect(page.getByRole("alert")).toBeVisible();
  expect(asked.filter((one) => one === "render")).toHaveLength(1);
  cut = false;
  await row(page, "Car audio").getByRole("button", { name: /^Render/ }).click();
  await expect.poll(() => asked.filter((one) => one === "render").length).toBe(2);
});
});

test("a full disk names the fix, and the render can be tried again after it", async ({ page }) => {
  const talk = await (await page.request.get("/api/videos/on-x")).json();
  const job = { job_id: "j", video_id: "on-x", kind: "car_m4a", status: "failed", progress: 40, label: "", eta_sec: null, error_code: "storage_full", error_message: "Storage full. Unpin episodes or delete old uploads." };
  await page.route("**/api/videos/on-x", (route) => route.fulfill({ json: { ...talk, render_jobs: [job] } }));
  let asked = 0;
  await page.route("**/pace/render", (route) => (asked++, route.fulfill({ status: 202, json: { ...job, status: "queued", error_code: null, error_message: null } })));
  for (const viewport of [DESKTOP, PHONE]) {
    await page.setViewportSize(viewport);
    await page.goto("/app/v/on-x?tab=summary");
    const car = row(page, "Car audio");
    await expect(car.getByRole("link", { name: "Open Storage" })).toBeVisible();
    await car.scrollIntoViewIfNeeded();
    await car.screenshot({ path: `${out}/storage-full-${viewport.width}.png` });
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await car.getByRole("button", { name: "Try again" }).click();
  }
  await expect.poll(() => asked).toBe(2);
});

test("a file given for a render isn't sent to be read, and one given for reading is", async ({ page }) => {
  const file = { name: "talk.mp3", mimeType: "audio/mpeg", buffer: Buffer.alloc(2000, 1) };
  const asked: boolean[] = [];
  await page.route("**/uploads/*/complete", (route) => {
    asked.push(Boolean(route.request().postDataJSON().read));
    return route.fulfill({ status: 202, json: { video_id: "x-blocked", job_id: null, duplicate: false } });
  });
  await page.goto("/app/v/x-blocked?tab=summary");
  for (const [n, from] of [row(page, "Natural Pace"), page.getByRole("alert")].entries()) {
    const picking = page.waitForEvent("filechooser");
    await from.getByRole("button", { name: "Upload the file" }).click();
    await (await picking).setFiles(file);
    await expect.poll(() => asked.length).toBe(n + 1);
    await expect(page.locator(".tray")).toHaveCount(0);
  }
  await expect.poll(() => asked).toEqual([false, true]);
});

test("a preset and the drawer change this video only, last through a reload, and reset", async ({ page }) => {
  const settings = async () => (await (await page.request.get("/api/settings")).json()).pacing;
  const before = await settings();
  await page.goto("/app/v/worst-case?tab=summary");
  await page.getByRole("button", { name: "Vedanta / Tamil Discourse" }).click();
  await expect(page.getByRole("button", { name: "Vedanta / Tamil Discourse" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Tune pacing" }).click();
  const drawer = page.getByRole("dialog", { name: "Tune pacing" });
  await expect(drawer).toContainText("Changed for this video only");
  const speed = drawer.getByRole("slider", { name: "Speech speed" });
  await speed.focus();
  await page.keyboard.press("ArrowRight");
  await expect(speed).toHaveAttribute("aria-valuetext", "1.2x");
  await drawer.getByLabel("What insights should focus on").fill("Explain every Tamil term");
  await drawer.getByRole("button", { name: "Done" }).click();
  await expect.poll(async () => (await (await page.request.get("/api/videos/worst-case")).json()).overrides).toMatchObject({ speech_speed: 1.2, kept_breath_sec: 0.25, focus: "Explain every Tamil term" });

  await page.reload();
  await page.getByRole("button", { name: "Tune pacing" }).click();
  await expect(speed).toHaveAttribute("aria-valuetext", "1.2x");
  expect(await settings()).toEqual(before);
  await drawer.getByRole("button", { name: "Reset to default" }).click();
  await expect(speed).toHaveAttribute("aria-valuetext", "1.25x");
  await expect(drawer.getByRole("button", { name: "Reset to default" })).toBeDisabled();
  // Nor does the old wish come back when the text box is left again.
  const focus = drawer.getByLabel("What insights should focus on");
  await expect(focus).toHaveValue("");
  await focus.focus();
  await page.keyboard.press("Tab");
  // Reset straight from the text box: leaving it saves, and the reset still comes last.
  await focus.fill("Only the verses");
  await focus.blur();
  await expect(drawer.getByRole("button", { name: "Reset to default" })).toBeEnabled();
  await focus.fill("Only the chants");
  await drawer.getByRole("button", { name: "Reset to default" }).click();
  await expect(drawer.getByRole("button", { name: "Reset to default" })).toBeDisabled();
  await expect(focus).toHaveValue("");
  expect((await (await page.request.get("/api/videos/worst-case")).json()).overrides.focus ?? null).toBeNull();
});
