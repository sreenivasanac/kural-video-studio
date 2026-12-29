import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, statSync } from "node:fs";
import { expect, seekTime, test } from "./base";

/** About 5 MB of WebM: five pieces at the test server's 1 MB each. */
function film(name: string, noise: string) {
  mkdirSync("e2e/.data/files", { recursive: true });
  const file = `e2e/.data/files/${name}.webm`;
  execFileSync("ffmpeg", ["-v", "error", "-y", "-f", "lavfi", "-i", `testsrc2=s=640x360:r=25:d=40,noise=alls=${noise}`, "-f", "lavfi", "-i", "sine=f=330:d=40",
    "-c:v", "libvpx", "-deadline", "realtime", "-cpu-used", "8", "-b:v", "1M", "-g", "25", "-c:a", "libopus", file]);
  return file;
}

const hash = (data: Buffer) => createHash("sha256").update(data).digest("hex");

test.use({ allowed: [/ERR_FAILED/] }); // the connection these tests cut on purpose

test("an interrupted upload carries on after a reload, and the film plays and jumps", async ({ page }) => {
  const file = film(`talk-${Date.now()}`, String(8 + (Date.now() % 9)));
  const sent: string[] = [];
  let cut = true;
  await page.route("**/api/uploads/*/chunk/*", (route) => {
    const n = route.request().url().split("/").at(-1)!;
    if (cut && Number(n) >= 2) return route.abort();
    sent.push(n);
    return route.continue();
  });
  await page.goto("/app");
  await page.getByLabel("Upload a video or audio file").setInputFiles(file);
  await expect.poll(() => sent.length).toBe(2);
  await page.reload(); // as if the browser was closed half-way
  const tray = page.locator(".tray");
  await expect(tray).toContainText("Choose the same file to carry on from there.");
  await page.screenshot({ path: `${process.env.PROOF_DIR ?? "e2e/.data/screens"}/upload-paused.png` });

  cut = false;
  await page.getByLabel(/^Choose .* again$/).setInputFiles(file);
  await expect(page).toHaveURL(/\/app\/v\//, { timeout: 20_000 });
  const pieces = Math.ceil(statSync(file).size / 1024 ** 2);
  expect(sent.map(Number).sort((a, b) => a - b)).toEqual([...Array(pieces).keys()]); // each piece once

  const video = page.locator("video");
  const stream = await video.getAttribute("src");
  const stored = await page.request.get(stream!);
  expect(hash(await stored.body())).toBe(hash(readFileSync(file)));

  const parts: string[] = [];
  page.on("response", (reply) => reply.url().endsWith(stream!) && parts.push(`${reply.status()} ${reply.headers()["content-range"]}`));
  // The worker reads the film with the scripted Gemini (offline.py) and the open page shows the result.
  const id = new URL(page.url()).pathname.split("/").at(-1)!;
  await page.getByRole("tab", { name: "Summary" }).click();
  await expect(page.locator(".rows .row")).toHaveCount(2, { timeout: 30_000 });
  await expect(page.getByRole("alert")).toHaveCount(0);
  const read = await (await page.request.get(`/api/videos/${id}`)).json();
  expect([read.status, read.job.status, read.transcript.engine]).toEqual(["ready", "done", "gemini-audio"]);
  await page.reload();
  const time = () => video.evaluate((v: HTMLVideoElement) => v.currentTime);
  /** The position, but only once pictures arrive there. */
  const shown = () => video.evaluate((v: HTMLVideoElement) => (!v.paused && !v.seeking && v.readyState >= 3 ? v.currentTime : -1));
  await expect(video).toBeVisible();
  const row = page.locator(".rows .row").nth(1);
  const took = await seekTime(() => row.click(), shown, 30);
  await expect.poll(time).toBeGreaterThan(30.5); // it really plays from there
  console.log(`upload: ${pieces} pieces, seek ${took} ms, ${parts.join(", ")}`);
  expect(took).toBeLessThanOrEqual(1500);
  expect(parts.length).toBeGreaterThan(0);
  expect(parts.every((part) => part.startsWith("206 bytes "))).toBe(true);
});
