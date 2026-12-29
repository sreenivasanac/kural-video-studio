import { test as base, expect, type Page } from "@playwright/test";

export const EMAIL = "owner@example.test";
export const PASSWORD = "browser-test-password";

/** Every test fails on a console error, a page error or anything the security policy blocked. */
export const test = base.extend<{ allowed: RegExp[]; clean: void }>({
  allowed: [[], { option: true }],
  clean: [
    async ({ page, allowed }, use) => {
      const problems: string[] = [];
      const note = (text: string) => !allowed.some((rule) => rule.test(text)) && problems.push(text);
      page.on("console", (message) => {
        // Only our own page: what YouTube and X log inside their frames isn't ours to fix.
        const from = message.location().url;
        const ours = !from || from.startsWith("http://localhost") || message.text().includes("Content Security Policy");
        if (message.type() === "error" && ours) note(`${message.text()} ${from}`);
      });
      page.on("pageerror", (error) => note(error.message));
      await use();
      expect(problems, "browser console").toEqual([]);
    },
    { auto: true },
  ],
});
export { expect };

export async function signIn(page: Page) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(EMAIL);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.waitForURL("**/app");
}

/** Where YouTube's own player is, read from inside its frame. */
export async function youtube(page: Page) {
  await expect.poll(() => page.frames().some((frame) => frame.url().includes("/embed/"))).toBe(true);
  const frame = page.frames().find((candidate) => candidate.url().includes("/embed/"))!;
  return {
    time: () => frame.evaluate(() => document.querySelector("video")?.currentTime ?? 0),
    /** The position, but only once pictures arrive there. */
    shown: () => frame.evaluate(() => {
      const video = document.querySelector("video");
      return video && !video.paused && !video.seeking && video.readyState >= 3 ? video.currentTime : -1;
    }),
    playing: () => frame.evaluate(() => {
      const video = document.querySelector("video");
      return Boolean(video && !video.paused && video.readyState >= 3 && !document.querySelector(".ad-showing"));
    }),
  };
}

/** Public pages, as a visitor sees them. A signed-in session is sent away from the login page. */
export const SIGNED_OUT = { cookies: [], origins: [] };
export const isPublic = (path: string) => !path.startsWith("/app");

/** The page really is the one asked for, and the visitor's version of it when signed out. */
export async function expectPage(page: Page, path: string) {
  await expect(page).toHaveURL((url) => url.pathname === path.split("?")[0]);
  if (path === "/login") await expect(page.getByLabel("Email")).toBeVisible();
  if (path.split("?")[0] === "/")
    await expect(page.getByRole("link", { name: "Sign in to paste any URL" })).toBeVisible();
}

/** Wait until what YouTube or X draws inside its frame is there. */
export async function outsideDrawn(page: Page) {
  const outside = page.locator('.frame iframe, .post iframe').first();
  const inside = outside.contentFrame().locator('.html5-video-player, article, [data-testid="error-detail"], .ytp-error').first();
  await expect(inside).toBeVisible({ timeout: 20_000 });
}

/** Milliseconds from `act` until the player really is at `sec`. */
export async function seekTime(act: () => Promise<void>, time: () => Promise<number>, sec: number) {
  const started = Date.now();
  await act();
  await expect.poll(async () => Math.abs((await time()) - sec), { intervals: [25] }).toBeLessThan(3);
  return Date.now() - started;
}

/** "1:05" is 65. */
export const seconds = (clock: string) => clock.split(":").reduce((total, part) => total * 60 + Number(part), 0);
