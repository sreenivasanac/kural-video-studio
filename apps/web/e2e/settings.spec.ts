import { expect, signIn, test } from "./base";

// Each test signs in for itself: some of them sign out again, which ends the session for good.
test.use({ storageState: { cookies: [], origins: [] } });
test.beforeEach(({ page }) => signIn(page));

test("a saved key is hidden, makes its models available, and can be removed", async ({ page }) => {
  const secret = "sk-ant-browser-test-000000001234";
  const replies: string[] = [];
  page.on("response", async (reply) => reply.url().includes("/api/") && !reply.url().includes("/events/") && replies.push(await reply.text().catch(() => "")));
  await page.goto("/app/settings#keys");
  await page.getByRole("button", { name: "Add key for Anthropic" }).click();
  await page.getByLabel("Anthropic key").fill(secret);
  await page.getByRole("button", { name: "Save" }).click();
  const row = page.locator("#keys li").filter({ hasText: "Anthropic" });
  await expect(row).toContainText("Your key ending 1234");
  await page.getByRole("link", { name: "Writing" }).click();
  await expect(page.locator("#models h2")).toBeVisible();
  await expect(page.locator("#models")).not.toContainText("Anthropic key needed");
  await page.getByRole("link", { name: "Keys and sign-in" }).click();
  await page.getByRole("button", { name: "Remove your Anthropic key" }).click();
  await expect(row).toContainText("Writes insights with Claude");
  expect(replies.join("")).not.toContain(secret);
});

test("an access token is shown once and works until it is revoked", async ({ page, playwright, baseURL }) => {
  await page.goto("/app/settings#tokens");
  await page.getByRole("button", { name: "Create a token" }).click();
  await page.getByLabel("Name").fill("Browser test");
  await page.getByRole("button", { name: "Create", exact: true }).click();
  const token = await page.locator("code.token").innerText();
  await page.getByRole("button", { name: "Close" }).click();
  await expect(page.locator("code.token")).toHaveCount(0);
  const outside = await playwright.request.newContext({ baseURL, extraHTTPHeaders: { Authorization: `Bearer ${token}` }, storageState: { cookies: [], origins: [] } });
  expect((await outside.get("/api/videos")).status()).toBe(200);
  expect((await outside.delete("/api/videos/worst-case")).status()).toBe(403); // read only
  await page.getByRole("button", { name: "Revoke token Browser test" }).click();
  await expect(page.getByText("Browser test")).toHaveCount(0);
  expect((await outside.get("/api/videos")).status()).toBe(401);
});

test("a passkey can be added and used to sign in", async ({ page }) => {
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("WebAuthn.enable");
  await cdp.send("WebAuthn.addVirtualAuthenticator", {
    options: { protocol: "ctap2", transport: "internal", hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true },
  });
  await page.goto("/app/settings#passkeys");
  await page.getByRole("button", { name: "Add a passkey" }).click();
  await expect(page.getByRole("button", { name: /^Remove passkey/ })).toBeVisible();
  await page.getByRole("link", { name: "General" }).click();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login/);
  await page.getByRole("button", { name: "Use a passkey" }).click();
  await expect(page).toHaveURL(/\/app/);
  await page.goto("/app/settings#passkeys");
  await page.getByRole("button", { name: /^Remove passkey/ }).click();
  await expect(page.getByRole("button", { name: /^Remove passkey/ })).toHaveCount(0);
});

test("theme and voice choices are kept", async ({ page }) => {
  await page.goto("/app/settings");
  await page.getByRole("button", { name: "Light", exact: true }).click();
  await page.getByRole("link", { name: "Keys and sign-in" }).click();
  const voices = page.getByRole("group", { name: "Accent Dub voice" });
  const names = await voices.getByRole("button").allInnerTexts();
  expect(names.map((name) => name.split("\n")[0])).toEqual(["Fish Audio S3 Pro", "Sarvam Bulbul v4 Flash", "Sarvam Bulbul v3", "Sarvam Dub"]);
  await voices.getByRole("button", { name: /Sarvam Dub/ }).click();
  await expect(voices.getByRole("button", { name: /Sarvam Dub/ })).toHaveAttribute("aria-pressed", "true");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await expect(voices.getByRole("button", { name: /Sarvam Dub/ })).toHaveAttribute("aria-pressed", "true");
});
