import AxeBuilder from "@axe-core/playwright";
import { mkdirSync, writeFileSync } from "node:fs";
import { expect, expectPage, isPublic, outsideDrawn, SIGNED_OUT, test } from "./base";

/** Every screen, in both themes and at both sizes: no serious accessibility problem, nothing cut off. */
const SCREENS: Record<string, string> = {
  home: "/",
  "home-summary": "/?tab=summary",
  "home-transcript-tamil": "/?tab=transcript&script=native",
  "home-transcript-sanskrit": "/?talk=kRVveygyTfw&tab=transcript&script=native",
  login: "/login",
  library: "/app",
  "library-search": "/app?q=ramanuja",
  "library-nothing": "/app?q=zzzz",
  insights: "/app/v/R3No-fFeiKs?tab=insights",
  "insights-qa": "/app/v/R3No-fFeiKs?tab=insights&format=qa&style=study",
  summary: "/app/v/R3No-fFeiKs?tab=summary",
  transcript: "/app/v/R3No-fFeiKs?tab=transcript",
  "transcript-translit": "/app/v/R3No-fFeiKs?tab=transcript&script=translit",
  "transcript-english": "/app/v/R3No-fFeiKs?tab=transcript&script=english",
  "transcript-found": "/app/v/R3No-fFeiKs?tab=transcript&find=ramanuja",
  "transcript-plain-english-talk": "/app/v/zjkBMFhNj_g?tab=transcript",
  "worst-case": "/app/v/worst-case?tab=summary",
  "embed-off": "/app/v/embed-off?tab=summary",
  "x-comments": "/app/v/on-x?tab=comments",
  private: "/app/v/private",
  blocked: "/app/v/blocked",
  "no-key": "/app/v/no-key",
  "no-speech": "/app/v/no-speech",
  working: "/app/v/working",
  unwritten: "/app/v/unwritten?tab=summary",
  missing: "/app/v/nothing-here",
  settings: "/app/settings",
  "pace-file": "/app/v/paced?tab=summary",
  "pace-faster": "/app/v/paced?tab=summary&play=faster",
  "pace-youtube": "/app/v/zjkBMFhNj_g?tab=summary",
  "pace-drawer": "/app/v/paced?tab=insights",
  "pace-x": "/app/v/on-x?tab=summary",
  "pace-x-blocked": "/app/v/x-blocked?tab=summary",
  car: "/app/car",
  "settings-listening": "/app/settings#listening",
  "settings-writing": "/app/settings#writing",
  "settings-access": "/app/settings#access",
  "settings-spending": "/app/settings#usage",
  "settings-storage": "/app/settings#storage",
};
/** Phase 2 screens also get twice the text size, and a walk through them with the Tab key. */
const PHASE_2 = /^(pace-|car$|settings)/;
const out = process.env.PROOF_DIR ?? "e2e/.data/screens";
mkdirSync(out, { recursive: true });

test.use({ allowed: [/404 \(Not Found\).*\/api\/videos\/nothing-here/] });

for (const [name, path] of Object.entries(SCREENS)) test.describe(() => {
  if (isPublic(path)) test.use({ storageState: SIGNED_OUT });
  test(name, async ({ page, viewport }, info) => {
    const theme = info.project.metadata.theme as string;
    await page.addInitScript((value) => localStorage.setItem("lucid-theme", value), theme);
    await page.goto(path);
    await expect(page.locator("h1:visible").first()).toBeVisible();
    await expectPage(page, path);
    await expect(page.locator(".skeleton, .frame-wait, .card-wait")).toHaveCount(name === "working" ? 1 : 0);
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
    if (name === "pace-drawer") await page.getByRole("button", { name: "Tune pacing" }).click();
    else if (name.startsWith("pace-")) await page.locator(".pace").scrollIntoViewIfNeeded();
    if (await page.locator(".frame iframe, .post iframe").count()) await outsideDrawn(page);
    else expect(["/", "/app/v/R3No-fFeiKs", "/app/v/on-x"], "a page with a player").not.toContain(path.split("?")[0]);

    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), "sideways scroll").toBeLessThanOrEqual(0);
    await page.screenshot({ path: `${out}/${name}-${info.project.name}.png`, animations: "disabled" });

    const found = await new AxeBuilder({ page }).exclude("iframe").analyze();
    const report = found.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.map((n) => `${n.target}: ${n.failureSummary}`) }));
    writeFileSync(`${out}/axe-${name}-${info.project.name}.json`, JSON.stringify({ path, theme, viewport, passes: found.passes.length, violations: report }, null, 1));
    expect(report.filter((v) => v.impact === "critical" || v.impact === "serious")).toEqual([]);

    if (!PHASE_2.test(name)) return;
    // Every stop shows where it is, and Tab never gets stuck.
    const stops = await page.evaluate(() => document.activeElement?.tagName);
    const seen = new Set<string>();
    for (let i = 0; i < 25; i++) {
      await page.keyboard.press("Tab");
      const stop = await page.evaluate(() => {
        const on = document.activeElement as HTMLElement;
        if (on === document.body || on.tagName === "IFRAME" || on.tagName === "VIDEO") return null;
        const ring = [on, on.parentElement!].some((el) => {
          const { outlineStyle, outlineWidth, boxShadow } = getComputedStyle(el);
          return (outlineStyle !== "none" && outlineWidth !== "0px") || boxShadow !== "none";
        });
        return { ring, what: `${on.tagName} ${on.getAttribute("aria-label") ?? on.textContent?.slice(0, 30)} ${on.id}` };
      });
      if (!stop) continue;
      expect(stop.ring, `focus ring on ${stop.what}, after ${stops}`).toBe(true);
      seen.add(stop.what);
    }
    expect(seen.size, "places Tab reaches").toBeGreaterThan(3);
    await page.evaluate(() => (document.activeElement as HTMLElement).blur());
    await expect(page.locator(".tip"), "the last button's tooltip closes").toHaveCount(0);
    // 200% zoom on a 1440 px screen is a 720 px page; 320 px is what a phone must still fit.
    for (const width of [720, 320]) {
      await page.setViewportSize({ width, height: 450 });
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), `sideways scroll at ${width}`).toBeLessThanOrEqual(0);
    }
  });
});
