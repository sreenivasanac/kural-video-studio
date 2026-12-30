import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, signIn, test } from "./base";

test.use({ storageState: { cookies: [], origins: [] } });
test.beforeEach(({ page }) => signIn(page));
const json = async (page: Page, path: string) => (await page.request.get(path)).json();

test("the podcast feed works without signing in, until its link is replaced", async ({ page, playwright, baseURL }) => {
  await page.goto("/app/settings#podcast");
  const link = await page.locator("code.feed").innerText();
  const outside = await playwright.request.newContext({ baseURL, storageState: { cookies: [], origins: [] } });
  const feed = await outside.get(link);
  expect([feed.status(), feed.headers()["cache-control"]]).toEqual([200, "private, no-store"]);
  const sound = /<enclosure[^>]*url="([^"]+)"/.exec(await feed.text())![1]!;
  const part = async (range: string) => {
    const reply = await outside.get(sound, { headers: { Range: range } });
    return [reply.status(), (await reply.body()).length];
  };
  const size = Number((await outside.head(sound)).headers()["content-length"]);
  expect(size).toBeGreaterThan(100_000);
  expect(await part("bytes=0-99")).toEqual([206, 100]);
  expect(await part("bytes=-50")).toEqual([206, 50]);
  expect((await part(`bytes=${size}-`))[0]).toBe(416);
  const start = await outside.get(link, { headers: { Range: "bytes=0-4" } }); // Apple's feed check
  expect([start.status(), await start.text()]).toEqual([206, "<?xml"]);

  await page.getByRole("button", { name: "Replace link" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Replace link" }).click();
  await expect(page.locator("code.feed")).not.toHaveText(link);
  expect([(await outside.get(link)).status(), (await outside.get(sound)).status()]).toEqual([404, 404]);
  expect((await outside.get(await page.locator("code.feed").innerText())).status()).toBe(200);
});

test("a channel preset is added, used by that channel's videos, edited and removed", async ({ page }) => {
  await page.goto("/app/settings#channels");
  await page.getByRole("button", { name: "Add channel preset" }).click();
  const form = page.getByRole("dialog", { name: "Add channel preset" });
  await form.getByLabel("Channel").fill("Andrej Karpathy");
  await form.getByLabel("Name", { exact: true }).fill("Karpathy");
  await form.getByRole("switch", { name: /Its own pacing/ }).click();
  await form.getByRole("slider", { name: "Speech speed" }).focus();
  await page.keyboard.press("End");
  await form.getByRole("button", { name: "Save preset" }).click();
  await expect(page.getByText("Preset saved")).toBeVisible();
  const [preset] = await json(page, "/api/presets");
  expect(preset).toMatchObject({ handle: "Andrej Karpathy", engine: null, model_id: null, pacing: { speech_speed: 2 } });
  // The other settings weren't touched, so they still follow the defaults.
  expect(Object.values(preset.pacing).filter((value) => value !== null)).toEqual([2]);
  expect((await json(page, "/api/videos/embed-off")).effective_pacing.speech_speed).toBe(2);
  expect((await json(page, "/api/videos/R3No-fFeiKs")).effective_pacing.speech_speed).toBe(1.25);

  await page.getByRole("button", { name: "Edit the preset Karpathy" }).click();
  await page.getByRole("switch", { name: /Its own pacing/ }).click();
  await page.getByRole("button", { name: "Save preset" }).click();
  await expect.poll(async () => (await json(page, "/api/videos/embed-off")).effective_pacing.speech_speed).toBe(1.25);
  await page.getByRole("button", { name: "Remove the preset Karpathy" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Remove preset" }).click();
  await expect.poll(() => json(page, "/api/presets")).toEqual([]);
});

test("instructions and limits are kept, and a wrong amount isn't sent", async ({ page }) => {
  await page.goto("/app/settings#prompts");
  await page.locator("#prompts").getByLabel("Summary").fill("Keep it under six sentences.");
  await page.getByRole("button", { name: "Save instructions" }).click();
  await expect.poll(async () => (await json(page, "/api/settings")).prompts.summary).toBe("Keep it under six sentences.");

  await page.goto("/app/settings#limits");
  const video = page.getByLabel("Never spend more on one video than");
  await video.fill("lots");
  await expect(page.getByText("Enter an amount in dollars.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Save limits" })).toBeDisabled();
  await video.fill("3.50");
  await page.getByRole("button", { name: "Save limits" }).click();
  await expect.poll(async () => (await json(page, "/api/settings")).limits.per_job_micro_usd).toBe(3_500_000);
  await page.reload();
  await expect(video).toHaveValue("3.50");
});

test("a part of Lucid can be hidden on this device", async ({ page }) => {
  await page.goto("/app/settings#modules");
  await expect(page.getByRole("link", { name: "Car Listen" })).toBeVisible();
  await page.getByRole("switch", { name: "Car Listen" }).click();
  await expect(page.getByRole("link", { name: "Car Listen" })).toHaveCount(0);
  await page.getByRole("switch", { name: /Faster video/ }).click();
  await page.goto("/app/v/paced");
  await expect(page.locator(".pace li")).toHaveCount(2);
  await expect(page.getByRole("link", { name: "Car Listen" })).toHaveCount(0);
  expect((await json(page, "/api/settings")).modules).toEqual({}); // other devices still show everything
});

for (const theme of ["dark", "light"]) {
  test(`a monthly limit of $0 is said in words, ${theme}`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("lucid-theme", value), theme);
    await page.route("**/api/settings", async (route) => {
      const reply = await route.fetch();
      await route.fulfill({ response: reply, json: { ...(await reply.json()), spent_micro_usd: 0, cap_micro_usd: 0 } });
    });
    await page.goto("/app/settings#usage");
    await expect(page.locator("#spending")).toContainText("The limit is $0, so nothing that costs money starts.");
    await expect(page.locator("#spending")).not.toContainText("NaN");
    await expect(page.locator("#spending").getByRole("progressbar")).toHaveCount(0);
    expect((await new AxeBuilder({ page }).include("#spending").analyze()).violations).toEqual([]);
  });
}
