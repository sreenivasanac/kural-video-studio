import { expect, seconds, seekTime, test, youtube } from "./base";

test.use({ storageState: { cookies: [], origins: [] } });

test("a real talk plays beside its ideas, and a timestamp jumps the player", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Get the point of a long YouTube talk in minutes");
  await expect(page.locator(".frame iframe")).toHaveAttribute("referrerpolicy", "strict-origin-when-cross-origin");
  await expect(page.getByRole("link", { name: "Watch on YouTube" })).toHaveAttribute("href", "https://www.youtube.com/watch?v=R3No-fFeiKs");

  // This talk has no advert, which would otherwise hold the player back for its length.
  await page.getByRole("button", { name: /large language models/ }).click();
  await expect(page.locator(".frame iframe")).toHaveAttribute("src", /zjkBMFhNj_g/);
  const player = await youtube(page);
  const first = page.getByRole("button", { name: /^Play from/ }).first();
  await first.click();
  await expect.poll(player.playing, { timeout: 20_000 }).toBe(true);
  const before = await player.time();
  await expect.poll(player.time).toBeGreaterThan(before + 1);
  await expect(page.locator(".strip .num").first()).not.toContainText("0:00 /");

  await page.getByRole("tab", { name: "Summary" }).click();
  // Both ends of this jump are in the talk's first minute. Deeper ones depend on YouTube's mood: it
  // holds back later parts from an address it finds too busy, on every site.
  const row = page.locator(".rows .row").first();
  const took = await seekTime(() => row.click(), player.shown, seconds(await row.locator(".t").innerText()));
  console.log(`YouTube seek, until it plays there: ${took} ms`);
  expect(took).toBeLessThanOrEqual(1500);
  const deep = page.locator(".rows .row").nth(4);
  await seekTime(() => deep.click(), player.time, seconds(await deep.locator(".t").innerText()));
});

test("switching talks and tabs is kept in the address", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: /Aparokshanubhuti/ }).click();
  await page.getByRole("tab", { name: "Transcript" }).click();
  await page.getByRole("button", { name: "Native" }).click();
  await expect(page.locator('.tr [lang="sa"]').first()).toBeVisible();
  await expect(page).toHaveURL(/talk=kRVveygyTfw/);
  const find = page.getByLabel("Search the transcript");
  await find.pressSequentially("upanishad"); // no letter is lost while the address changes
  await expect(find).toHaveValue("upanishad");
  await expect(page).toHaveURL(/script=native.*find=upanishad/);
  await find.clear();
  await page.reload();
  await expect(page.getByRole("button", { name: "Native" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".frame iframe")).toHaveAttribute("src", /kRVveygyTfw/);

  await page.getByRole("button", { name: /large language models/ }).click();
  await expect(page.getByRole("group", { name: "Script" })).toHaveCount(0); // all English
});

test("the style, format and length menus change what is shown", async ({ page }) => {
  await page.goto("/");
  const points = page.locator(".pane .pts li");
  await expect(points.first()).toBeVisible();
  const all = await points.count();
  const pick = async (menu: string, choice: string) => {
    await page.getByRole("combobox", { name: menu }).click();
    await page.getByRole("option", { name: choice }).click();
  };
  await pick("Length", "Concise");
  await expect.poll(() => points.count()).toBeLessThan(all);
  await pick("Format", "Q&A");
  await expect(page.locator(".pane dl.qa dt").first()).toBeVisible();
  const heading = await page.locator(".pane h3").first().innerText();
  await pick("Style", "Study");
  await expect(page.locator(".pane h3").first()).not.toHaveText(heading);
  await expect(page).toHaveURL(/style=study/);
});

test("real comments load live", async ({ page }) => {
  // The test server has no YouTube key, so the reply is a stand-in. The live run checks the real thing.
  await page.route("**/api/showcase/*/comments", (route) =>
    route.fulfill({ json: { status: "ok", tldr: null, comments: [{ author: "@listener", avatar: null, likes: 1200, text: "Thank you" }] } }));
  await page.goto("/?tab=comments");
  await expect(page.locator(".cmt")).toContainText("1.2K");
});

test("light mode stays after a reload, with no flash of dark", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Switch to light mode" }).click();
  await page.goto("/", { waitUntil: "commit" });
  await page.waitForSelector("body", { state: "attached" });
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light", { timeout: 100 });
  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});

test("the pace samples keep your place when you switch between them", async ({ page }) => {
  await page.goto("/");
  const pace = page.locator(".listen").first();
  const audio = pace.locator("audio");
  await pace.getByRole("button", { name: "Play Original" }).click();
  await expect.poll(() => audio.evaluate((a: HTMLAudioElement) => a.currentTime)).toBeGreaterThan(1);
  const share = () => audio.evaluate((a: HTMLAudioElement) => a.currentTime / a.duration);
  const before = await share();
  await pace.getByRole("button", { name: /^Natural faster/ }).click();
  await expect(audio).toHaveAttribute("src", "/samples/faster.mp3");
  await expect.poll(share).toBeGreaterThan(before);
  expect(await share()).toBeLessThan(before + 0.1);
  await pace.getByRole("button", { name: "Pause Natural faster" }).click();

  const voice = page.locator(".listen").nth(1);
  await expect(voice).toContainText("AI-converted sample");
  await voice.getByRole("button", { name: "Play AI-converted sample" }).click();
  await expect.poll(() => voice.locator("audio").evaluate((a: HTMLAudioElement) => a.currentTime)).toBeGreaterThan(0.5);
});

test("the main button leads to sign in", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Sign in to paste any URL" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByText("Lucid is invite-only")).toBeVisible();
});
