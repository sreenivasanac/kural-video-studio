import { writeFileSync } from "node:fs";
import { expect, test } from "./base";

/** After everything else: it deletes the rendered files the other tests play. */
test("clearing storage keeps uploads and podcast episodes, and an unpinned episode leaves the feed", async ({ page }) => {
  const storage = async () => (await page.request.get("/api/settings/storage")).json();
  const { feed_url } = await (await page.request.get("/api/rss")).json();
  const episodes = async () => ((await (await page.request.get(feed_url)).text()).match(/<enclosure/g) ?? []).length;
  const before = await storage();
  expect(before.upload_bytes).toBeGreaterThan(0);
  expect(before.evictable_bytes).toBeGreaterThan(0);
  await page.goto("/app/settings#storage");
  await page.getByRole("button", { name: "Purge unpinned cache" }).click();
  await expect(page.getByRole("button", { name: "Purge unpinned cache" })).toBeDisabled();
  const after = await storage();
  writeFileSync(`${process.env.PROOF_DIR ?? "e2e/.data/screens"}/storage-purge.json`, JSON.stringify({ before, after }, null, 1));
  expect(after).toMatchObject({ evictable_bytes: 0, upload_bytes: before.upload_bytes, pinned_bytes: before.pinned_bytes });
  expect(after.used_bytes).toBe(before.used_bytes - before.evictable_bytes);
  expect(await episodes()).toBe(1);

  await page.getByRole("button", { name: /^Unpin/ }).click();
  await expect(page.getByRole("button", { name: /^Unpin/ })).toHaveCount(0);
  expect(await episodes()).toBe(0);
  await page.getByRole("button", { name: "Purge unpinned cache" }).click();
  await expect.poll(async () => (await storage()).used_bytes).toBe(before.upload_bytes);
  await page.goto("/app/car");
  await expect(page.getByRole("heading", { name: "No Car Audio episodes yet" })).toBeVisible();
});
