import { expect, seconds, seekTime, test, youtube } from "./base";

const refused = { allowed: [/ 4\d\d \(/] }; // the browser logs refusals these tests cause on purpose

test("a signed-in timestamp jumps YouTube, and a reload keeps the view", async ({ page }) => {
  await page.goto("/app/v/zjkBMFhNj_g?tab=summary");
  const player = await youtube(page);
  await page.locator(".rows .row").nth(1).click();
  await expect.poll(player.playing, { timeout: 20_000 }).toBe(true);
  const chapter = page.getByRole("group", { name: "Chapters" }).getByRole("button").nth(3);
  await seekTime(() => chapter.click(), player.time, seconds((await chapter.locator(".num").textContent())!));
  await expect(chapter).toHaveAttribute("aria-current", "true");
  const first = page.getByRole("group", { name: "Chapters" }).getByRole("button").first();
  const took = await seekTime(() => first.click(), player.shown, seconds((await first.locator(".num").textContent())!));
  console.log(`YouTube seek, until it plays there: ${took} ms`);
  expect(took).toBeLessThanOrEqual(1500);

  await page.goto("/app/v/R3No-fFeiKs");
  await page.getByRole("tab", { name: "Transcript" }).click();
  await page.getByRole("button", { name: "Translit" }).click();
  await page.getByLabel("Search the transcript").fill("ramanuja");
  await page.reload();
  await expect(page.getByRole("button", { name: "Translit" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Search the transcript")).toHaveValue("ramanuja");
  await expect(page.locator("mark.found").first()).toBeVisible();
});

test("all four scripts, and the switch for a plain English talk", async ({ page }) => {
  await page.goto("/app/v/R3No-fFeiKs?tab=transcript");
  for (const [script, seen] of [["Native", '.tr [lang="ta"]'], ["Translit", ".tr"], ["English", ".tr"], ["Codemix", ".tr"]] as const) {
    await page.getByRole("button", { name: script, exact: true }).click();
    await expect(page.locator(seen).first()).toBeVisible();
  }
  await page.goto("/app/v/zjkBMFhNj_g?tab=transcript");
  await expect(page.locator(".tr").first()).toBeVisible();
  await expect(page.getByRole("group", { name: "Script" })).toHaveCount(0);
  const toggle = page.getByRole("switch", { name: /Indian-language scripts/ });
  await toggle.click();
  await expect(page.getByRole("group", { name: "Script" })).toBeVisible();
  await toggle.click();
  await expect(page.getByRole("group", { name: "Script" })).toHaveCount(0);
});

test("a video that can't be embedded has plain times and a link", async ({ page }) => {
  await page.goto("/app/v/embed-off?tab=summary");
  await expect(page.getByText("can only be watched on YouTube")).toBeVisible();
  await expect(page.locator(".rows .t-plain").first()).toBeVisible();
  await expect(page.locator(".rows button")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Watch on YouTube" })).toBeVisible();
});

test("a post on X that has no file shows the post", async ({ page }) => {
  await page.goto("/app/v/on-x?tab=comments");
  await expect(page.getByText("Comments aren't available for X videos")).toBeVisible();
  await expect(page.locator('iframe[src*="platform.twitter.com"]')).toBeVisible();
  await page.getByRole("tab", { name: "Summary" }).click();
  await expect(page.locator(".rows button")).toHaveCount(0);
});

for (const [id, says, action] of [
  ["private", "This video is private.", "Upload the file"],
  ["blocked", "YouTube blocked this server from downloading the video.", "Upload the file"],
  ["no-key", "Add your Gemini key in Settings to use this.", "Open Settings"],
  ["no-speech", "Lucid couldn't hear any speech in this video.", "Upload the file"],
] as const) {
  test(`${id}: says what went wrong and what to do`, async ({ page }) => {
    await page.goto(`/app/v/${id}`);
    const alert = page.getByRole("alert").filter({ hasText: says });
    await expect(alert).toBeVisible();
    await expect(alert.getByText(action)).toBeVisible();
  });
}

test("progress of a running job", async ({ page }) => {
  await page.goto("/app/v/working");
  await expect(page.getByRole("progressbar", { name: "Reading the video" })).toHaveAttribute("aria-valuenow", "40");
  await expect(page.locator(".msg").getByText("Listening to the talk")).toBeVisible();
});

test("pasting a video you already have opens it and says so", async ({ page }) => {
  await page.goto("/app");
  await page.getByLabel("Paste any YouTube or X URL").fill("https://youtu.be/R3No-fFeiKs?t=30");
  await page.getByRole("button", { name: "Analyze" }).click();
  await expect(page).toHaveURL(/\/app\/v\/R3No-fFeiKs/);
  await expect(page.getByText("You already have this video.")).toBeVisible();
});

test.describe("refusals", () => {
  test.use(refused);

  test("an address that isn't a video", async ({ page }) => {
    await page.goto("/app");
    const url = page.getByLabel("Paste any YouTube or X URL");
    await url.fill("https://example.com/talk");
    await page.getByRole("button", { name: "Analyze" }).click();
    await expect(page.getByRole("alert")).toContainText("You can also upload the file.");
    await expect(url).toHaveAttribute("aria-invalid", "true");
  });

  test("a large cost needs a yes, and only that amount is confirmed", async ({ page }) => {
    const sent: unknown[] = [];
    await page.route("**/api/videos/ingest", async (route) => {
      const body = route.request().postDataJSON();
      sent.push(body.confirmed_max_micro_usd ?? null);
      if (sent.length === 1)
        return route.fulfill({ status: 402, json: { detail: { code: "needs_confirmation", message: "Confirm", estimated_micro_usd: 260_000, spent_micro_usd: 0, cap_micro_usd: 15_000_000 } } });
      return route.fulfill({ status: 202, json: { video_id: "zjkBMFhNj_g", job_id: "j", duplicate: false } });
    });
    await page.goto("/app");
    await page.getByLabel("Paste any YouTube or X URL").fill("https://youtu.be/aaaaaaaaaaa");
    await page.getByRole("button", { name: "Analyze" }).click();
    await expect(page.getByRole("dialog", { name: "Spend about $0.26?" })).toBeVisible();
    await page.screenshot({ path: `${process.env.PROOF_DIR ?? "e2e/.data/screens"}/confirm-cost.png` });
    await page.getByRole("button", { name: "Go ahead" }).click();
    await expect(page).toHaveURL(/zjkBMFhNj_g/);
    expect(sent).toEqual([null, 260_000]);
  });

  test("the monthly limit stops, with no way through", async ({ page }) => {
    await page.route("**/api/videos/ingest", (route) =>
      route.fulfill({ status: 402, json: { detail: { code: "over_cap", message: "Limit", estimated_micro_usd: 200_000, spent_micro_usd: 14_900_000, cap_micro_usd: 15_000_000 } } }));
    await page.goto("/app");
    await page.getByLabel("Paste any YouTube or X URL").fill("https://youtu.be/aaaaaaaaaaa");
    await page.getByRole("button", { name: "Analyze" }).click();
    await expect(page.getByRole("dialog", { name: "Monthly limit reached" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Go ahead" })).toHaveCount(0);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await expect(page).toHaveURL(/\/app$/);
  });

  test("a cited answer jumps the player", async ({ page }) => {
    await page.route("**/api/videos/*/ask", (route) =>
      route.fulfill({ json: { answer: "The qualities come in groups [0:40].", citations: [{ label: "0:40", sec: 40 }], model_id: "x", cost_micro_usd: 0 } }));
    await page.goto("/app/v/zjkBMFhNj_g?tab=summary");
    // The first play includes YouTube's own start, so the jump is measured on a playing video.
    const player = await youtube(page);
    await page.locator(".rows .row").first().click();
    await expect.poll(player.playing, { timeout: 20_000 }).toBe(true);
    await page.getByLabel("Ask about this talk").fill("How are the qualities described?");
    await page.keyboard.press("Enter");
    const cited = page.locator(".answer").getByRole("button", { name: "Play from 0:40" });
    const took = await seekTime(() => cited.click(), player.shown, 40);
    console.log(`YouTube seek from a cited answer, until it plays there: ${took} ms`);
    expect(took).toBeLessThanOrEqual(1500);
  });
});

test("library search finds words that were said", async ({ page }) => {
  await page.goto("/app");
  await page.getByLabel("Search titles and everything said").fill("ramanuja");
  await expect(page.locator(".card-match").first()).toContainText(/ramanuja/i);
  await expect(page).toHaveURL(/q=ramanuja/);
  await page.locator("a.card").first().click();
  await expect(page.locator("mark.found").first()).toBeVisible();
});

test("a word found in the original script opens in that script", async ({ page }) => {
  await page.goto(`/app?q=${encodeURIComponent("ராமானுஜர்")}`);
  await page.locator('a.card[href*="R3No-fFeiKs"]').click();
  await expect(page.getByRole("button", { name: "Native", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator("mark.found").first()).toBeVisible();
});

test("Back returns to the previous tab", async ({ page }) => {
  await page.goto("/app/v/R3No-fFeiKs?tab=summary");
  await page.getByRole("tab", { name: "Transcript" }).click();
  await page.getByLabel("Search the transcript").pressSequentially("rama");
  await page.goBack();
  await expect(page.getByRole("tab", { name: "Summary" })).toHaveAttribute("aria-selected", "true");
});

test("a reading that stopped before the summary spends nothing until asked, then shows both", async ({ page }) => {
  const asked: string[] = [];
  await page.route("**/api/videos/unwritten/analyze", async (route) => {
    asked.push(route.request().postDataJSON().kind);
    await route.fulfill({ json: { kind: "summary", model_id: "x" } });
  });
  await page.goto("/app/v/unwritten?tab=insights");
  await expect(page.getByText("aren't written yet")).toBeVisible();
  await expect(page.locator(".strip rect")).toHaveCount(0); // no audio, so no made-up bars
  await expect(page.getByText("Long pause")).toHaveCount(0);
  await expect(page.getByRole("slider", { name: "Position in the talk" })).toBeVisible();
  expect(asked).toEqual([]);

  const written = await (await page.request.get("/api/videos/zjkBMFhNj_g")).json();
  await page.route("**/api/videos/unwritten", async (route) => {
    const now = await (await route.fetch()).json();
    await route.fulfill({ json: { ...now, summary: written.summary, insights: written.insights } });
  });
  await page.getByRole("button", { name: "Write them" }).click();
  await expect(page.locator(".pane .pts li").first()).toBeVisible();
  expect(asked).toEqual(["summary"]);
  await page.getByRole("tab", { name: "Summary" }).click();
  await expect(page.locator(".rows .row").first()).toBeVisible();
});

test("signed out, the app asks you to sign in and brings you back", async ({ browser, baseURL }) => {
  const context = await browser.newContext({ baseURL, storageState: { cookies: [], origins: [] } });
  const page = await context.newPage();
  await page.goto("/app/v/R3No-fFeiKs?tab=summary");
  await expect(page).toHaveURL(/\/login\?next=/);
  await page.getByLabel("Email").fill("owner@example.test");
  await page.getByLabel("Password").fill("wrong-password-here");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await page.getByLabel("Password").fill("browser-test-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/app\/v\/R3No-fFeiKs\?tab=summary/);
  await context.close();
});
