import { expect, signIn, test } from "./base";
import { PHONE } from "../playwright.config";

// Its own session: signing out ends it for good. The browser itself logs each request that finds no connection.
test.use({
  viewport: PHONE, isMobile: true, hasTouch: true, serviceWorkers: "allow", storageState: { cookies: [], origins: [] },
  allowed: [/ERR_INTERNET_DISCONNECTED/],
});
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    const handlers: Record<string, MediaSessionActionHandler | null> = {};
    Object.assign(window, { handlers });
    const real = navigator.mediaSession.setActionHandler.bind(navigator.mediaSession);
    navigator.mediaSession.setActionHandler = (action, handler) => (real(action, handler), void (handlers[action] = handler));
  });
  await signIn(page);
});

test("the main controls are large, and the lock screen's buttons work", async ({ page }) => {
  await page.goto("/app/car");
  await expect(page.getByRole("heading", { name: "Tiruppavai, a minute of verse 11" })).toBeVisible();
  const size = async (name: string) => (await page.locator(".transport").getByRole("button", { name, exact: true }).boundingBox())!;
  for (const name of ["Back 15 seconds", "Forward 30 seconds", "Previous chapter", "Next chapter"]) {
    const box = await size(name);
    expect(Math.min(box.width, box.height), name).toBeGreaterThanOrEqual(60);
  }
  expect((await size("Play")).width).toBeGreaterThanOrEqual(72);
  expect(await page.evaluate(() => {
    const { title, artist } = navigator.mediaSession.metadata!;
    const { handlers } = window as unknown as { handlers: Record<string, unknown> };
    return { title, artist, set: Object.keys(handlers).filter((name) => handlers[name]).sort() };
  })).toEqual({
    title: "Tiruppavai, a minute of verse 11", artist: "Dushyanth Sridhar",
    set: ["nexttrack", "pause", "play", "seekbackward", "seekforward", "seekto"], // nothing before the first chapter
  });

  const press = (action: string, detail = {}) => page.evaluate(([name, more]) => (window as unknown as { handlers: Record<string, (d: object) => void> }).handlers[name as string]!(more as object), [action, detail] as const);
  const at = () => page.locator("audio").evaluate((audio: HTMLAudioElement) => ({ sec: audio.currentTime, paused: audio.paused }));
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await expect.poll(async () => (await at()).sec).toBeGreaterThan(0.5);
  const line = page.locator(".car-lines .now");
  await expect(line.locator('[lang="ta"]')).toBeVisible();
  await press("nexttrack");
  await expect(page.locator(".car-chapter")).toHaveText("The cattle");
  await press("seekto", { seekTime: 30 });
  await expect.poll(async () => (await at()).sec).toBeGreaterThan(29.9);
  await press("seekbackward");
  await expect.poll(async () => (await at()).sec).toBeLessThan(18);
  await press("pause");
  await expect(page.getByRole("button", { name: "Play", exact: true })).toBeVisible();
  expect((await at()).paused).toBe(true);
  expect(await page.evaluate(() => navigator.mediaSession.playbackState)).toBe("paused");
});

test("a saved episode survives a reload without a connection, and signing out removes it", async ({ page, context }) => {
  await page.goto("/app/car");
  await page.getByRole("button", { name: "Save offline" }).click();
  await expect(page.getByRole("button", { name: "Saved", exact: true })).toBeVisible();
  // "Saved" has to be true at once: nothing here waits for the app's own files.
  await context.setOffline(true);
  await page.reload();
  await expect(page.getByText("You're offline. Saved episodes still play.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Tiruppavai, a minute of verse 11" })).toBeVisible();
  const at = () => page.locator("audio").evaluate((audio: HTMLAudioElement) => audio.currentTime);
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await expect.poll(at).toBeGreaterThan(0.5);
  await page.getByRole("button", { name: "Forward 30 seconds" }).click();
  await expect.poll(at).toBeGreaterThan(30.5);
  const part = await page.evaluate(async () => {
    const reply = await fetch(document.querySelector("audio")!.src, { headers: { Range: "bytes=100-199" } });
    return [reply.status, reply.headers.get("Content-Range")!.split("/")[0], (await reply.arrayBuffer()).byteLength];
  });
  expect(part).toEqual([206, "bytes 100-199", 100]);

  await page.goto("/app");
  await expect(page.getByRole("heading", { name: "You're offline" })).toBeVisible();
  await context.setOffline(false);
  await page.goto("/app/settings#account");
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);
  expect(await page.evaluate(async () => [await caches.has("lucid-car-audio-v1"), (await indexedDB.databases()).map(({ name }) => name)])).toEqual([false, []]);
  // Signed out for real is never mistaken for offline.
  await page.goto("/app/car");
  await expect(page).toHaveURL(/\/login\?next=%2Fapp%2Fcar/);
});

test("an episode that only this device still has can be played and removed", async ({ page }) => {
  await page.goto("/app/car");
  await page.getByRole("button", { name: "Save offline" }).click();
  await expect(page.getByRole("button", { name: "Saved", exact: true })).toBeVisible();
  // The server made room by deleting its copy.
  await page.route("**/api/car/episodes", (route) => route.fulfill({ json: [] }));
  await page.reload();
  await page.getByRole("button", { name: "Episodes" }).click();
  await expect(page.getByRole("dialog", { name: "Episodes" })).toContainText("Only on this device");
  await page.keyboard.press("Escape");
  await expect(page.locator(".car-extras").getByRole("button", { name: "Only on this device" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "In podcast" })).toHaveCount(0);
  await page.screenshot({ path: `${process.env.PROOF_DIR ?? "e2e/.data/screens"}/car-only-here.png` });
  await page.getByRole("button", { name: "Play", exact: true }).click();
  await expect.poll(() => page.locator("audio").evaluate((audio: HTMLAudioElement) => audio.currentTime)).toBeGreaterThan(0.3);
  await page.getByRole("button", { name: "Saved", exact: true }).click();
  await expect(page.getByRole("heading", { name: "No Car Audio episodes yet" })).toBeVisible();
  expect(await page.evaluate(async () => (await (await caches.open("lucid-car-audio-v1")).keys()).length)).toBe(0);
});

test("a saved episode can be removed without a connection", async ({ page, context }) => {
  await page.goto("/app/car");
  await page.getByRole("button", { name: "Save offline" }).click();
  await expect(page.getByRole("button", { name: "Saved", exact: true })).toBeVisible();
  await context.setOffline(true);
  await page.reload();
  await page.getByRole("button", { name: "Saved", exact: true }).click();
  await expect(page.getByRole("heading", { name: "You're offline" })).toBeVisible();
});
