import AxeBuilder from "@axe-core/playwright";
import type { Locator, Page } from "@playwright/test";
import { expect, expectPage, isPublic, SIGNED_OUT, test } from "./base";

const PROOF = process.env.PROOF_DIR ?? "e2e/.data/screens";

/** Press Tab until this control has the focus, checking that every stop on the way shows its focus ring. */
async function tabTo(page: Page, name: RegExp | string, role = "") {
  for (let presses = 0; presses < 60; presses++) {
    await page.keyboard.press("Tab");
    const at = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement;
      if (el.tagName === "IFRAME" || el === document.body) return null;
      const style = getComputedStyle(el);
      return {
        name: (el.getAttribute("aria-label") ?? el.innerText ?? "").trim(), role: el.getAttribute("role") ?? "",
        ring: style.outlineStyle !== "none" && parseFloat(style.outlineWidth) >= 2,
      };
    });
    if (!at) continue;
    expect(at.ring, `focus ring on “${at.name}”`).toBe(true);
    if (at.role === role || !role) if (typeof name === "string" ? at.name === name : name.test(at.name)) return;
  }
  throw new Error(`Tab never reached ${name}`);
}

test("everything works from the keyboard alone", async ({ page }) => {
  // YouTube's own controls inside its frame would take a dozen presses; they are YouTube's to test.
  await page.goto("/app/v/embed-off?tab=insights");
  await expect(page.getByRole("tab", { name: "Insights" })).toBeVisible();
  await tabTo(page, "Insights", "tab");
  await page.screenshot({ path: `${PROOF}/focus-ring-dark.png` });
  for (const tab of ["Summary", "Comments", "Transcript"]) {
    await page.keyboard.press("ArrowRight");
    await expect(page.getByRole("tab", { name: tab })).toHaveAttribute("aria-selected", "true");
  }
  await page.keyboard.press("ArrowRight"); // round to the start
  await expect(page.getByRole("tab", { name: "Insights" })).toHaveAttribute("aria-selected", "true");

  await tabTo(page, "Tune the insights");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog", { name: "Tune the insights" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Tune the insights" })).toBeFocused();

  await tabTo(page, "Format", "combobox");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("option", { name: "List" })).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("option", { name: "Prose" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/format=prose/);
  await expect(page.getByRole("combobox", { name: "Format" })).toBeFocused();
});

test("menus and dialogs of the signed-in pages open, trap the focus and give it back", async ({ page }) => {
  await page.goto("/app/v/private");
  await expect(page.getByRole("button", { name: "Delete video" })).toBeVisible();
  const model = page.getByRole("button", { name: /^Model:/ });
  await model.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog", { name: "Model for this video" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(model).toBeFocused();

  const remove = page.locator("#root").getByRole("button", { name: "Delete video" });
  await remove.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Delete this video?" });
  await expect(dialog).toBeVisible();
  for (let i = 0; i < 5; i++) {
    await page.keyboard.press("Tab");
    expect(await dialog.evaluate((el) => el.contains(document.activeElement) || document.activeElement?.hasAttribute("data-base-ui-focus-guard"))).toBe(true);
  }
  await page.keyboard.press("Escape");
  await expect(remove).toBeFocused();
});

test("the light theme has a visible focus ring too", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("lucid-theme", "light"));
  await page.goto("/app/settings");
  await expect(page.getByRole("heading", { name: "Appearance" })).toBeVisible();
  await tabTo(page, "Light");
  await page.screenshot({ path: `${PROOF}/focus-ring-light.png` });
});

/** Tab once round an open panel. Every stop is in the panel or, beside a panel that leaves the page usable,
 *  on the page. Each shows its focus ring, and nothing of the panel is cut off. */
async function walk(page: Page, panel: Locator, controls: string[]) {
  const reached = new Set<string>();
  for (let i = 0; i < 60 && controls.some((name) => !reached.has(name)); i++) {
    await page.keyboard.press("Tab");
    const at = await panel.evaluate((box) => {
      const el = document.activeElement as HTMLElement;
      if (!box.contains(el) || el === box || el.hasAttribute("data-base-ui-focus-guard")) return null;
      const named = el.getAttribute("aria-labelledby")?.split(" ").map((id) => document.getElementById(id)?.innerText ?? "").join(" ");
      const label = el.getAttribute("aria-label") ?? named ?? (el as HTMLInputElement).labels?.[0]?.innerText ?? el.innerText;
      const ring = [el, el.parentElement!].some((one) => {
        const { outlineStyle, outlineWidth, boxShadow } = getComputedStyle(one);
        return (outlineStyle !== "none" && outlineWidth !== "0px") || boxShadow !== "none";
      });
      return { name: label.trim().split("\n")[0]!, ring };
    });
    if (!at) continue;
    expect(at.ring, `focus ring on “${at.name}”`).toBe(true);
    reached.add(at.name);
  }
  expect(controls.filter((name) => !reached.has(name)), `not reached, of ${[...reached].join(" | ")}`).toEqual([]);
}
async function fits(page: Page, panel: Locator) {
  const before = page.viewportSize()!;
  for (const width of [720, 320]) {
    await page.setViewportSize({ width, height: 640 });
    // It slides in, so wait until it has arrived.
    await expect.poll(() => panel.evaluate((box) => {
      const lost = [...box.querySelectorAll<HTMLElement>("button, a, input, textarea, h2, label")].filter((el) => {
        const { left, right, width: wide } = el.getBoundingClientRect();
        return wide > 1 && (left < -1 || right > innerWidth + 1);
      }).map((el) => el.innerText || el.id);
      return [...lost, ...(box.scrollWidth > box.clientWidth + 1 ? ["sideways scroll"] : [])];
    }), `cut off at ${width}`).toEqual([]);
  }
  await page.setViewportSize(before);
}
async function serious(page: Page) {
  // Half faded in, every colour is too pale.
  await page.evaluate(() => Promise.all(document.getAnimations().filter((a) => a.effect?.getTiming().iterations !== Infinity).map((a) => a.finished.catch(() => {}))));
  return (await new AxeBuilder({ page }).exclude("iframe").analyze()).violations
    .filter(({ impact }) => impact === "critical" || impact === "serious")
    .map(({ id, nodes }) => `${id}: ${nodes.map(({ target }) => target).join()}`);
}

for (const theme of ["dark", "light"]) test.describe(`panels, ${theme}`, () => {
  test.beforeEach(({ page }) => page.addInitScript((value) => localStorage.setItem("lucid-theme", value), theme));

  test("the pacing drawer", async ({ page }) => {
    await page.goto("/app/v/paced?tab=insights");
    const opener = page.getByRole("button", { name: "Tune pacing" });
    await opener.focus();
    await page.keyboard.press("Enter");
    const drawer = page.getByRole("dialog", { name: "Tune pacing" });
    await expect(drawer).toBeVisible();
    await walk(page, drawer, ["Speech speed", "Speed through pauses", "Keep music and chanting", "From chapter", "Through chapter", "What insights should focus on", "Done"]);
    expect(await serious(page)).toEqual([]);
    await fits(page, drawer);
    await drawer.getByRole("button", { name: "Done" }).focus();
    await page.keyboard.press("Enter");
    await expect(drawer).toBeHidden();
    await expect(opener).toBeFocused();
  });

  test("the channel preset editor", async ({ page }) => {
    await page.goto("/app/settings#channels");
    const opener = page.getByRole("button", { name: "Add channel preset" });
    await opener.focus();
    await page.keyboard.press("Enter");
    const drawer = page.getByRole("dialog", { name: "Add channel preset" });
    await expect(drawer).toBeVisible();
    await drawer.getByRole("switch", { name: /Its own pacing/ }).focus();
    await page.keyboard.press("Space");
    const speed = drawer.getByRole("slider", { name: "Speech speed" });
    await speed.focus();
    await page.keyboard.press("ArrowRight");
    await expect(speed).toHaveAttribute("aria-valuetext", "1.3x");
    await drawer.getByLabel("Channel").fill("@someone"); // so that "Save preset" can have the focus
    await walk(page, drawer, ["Name", "Language mixed into the talks", "Get the words from", "Speech speed", "What insights should focus on", "Cancel", "Save preset"]);
    expect(await serious(page)).toEqual([]);
    await fits(page, drawer);
    await page.keyboard.press("Escape");
    await expect(drawer).toBeHidden();
    await expect(opener).toBeFocused();
  });

  test("the question before the podcast link is replaced", async ({ page }) => {
    await page.goto("/app/settings#podcast");
    const link = await page.locator("code.feed").innerText();
    const opener = page.getByRole("button", { name: "Replace link" });
    await opener.focus();
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible();
    await walk(page, dialog, ["Replace link"]);
    expect(await serious(page)).toEqual([]);
    await fits(page, dialog);
    await page.keyboard.press("Escape");
    await expect(dialog).toBeHidden();
    await expect(opener).toBeFocused();
    await expect(page.locator("code.feed")).toHaveText(link);
  });

  test("the list of episodes on a phone", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/app/car");
    const opener = page.getByRole("button", { name: "Episodes" });
    await opener.focus();
    await page.keyboard.press("Enter");
    const sheet = page.getByRole("dialog", { name: "Episodes" });
    await expect(sheet).toBeVisible();
    await walk(page, sheet, ["Tiruppavai, a minute of verse 11", "Copy podcast link"]);
    expect(await serious(page)).toEqual([]);
    await fits(page, sheet);
    await sheet.getByRole("button", { name: /Tiruppavai/ }).focus();
    await page.keyboard.press("Enter");
    await expect(sheet).toBeHidden();
    await expect(opener).toBeFocused();
  });
});

for (const [name, viewport] of [["200% zoom", { width: 720, height: 450 }], ["320 px wide", { width: 320, height: 640 }]] as const) {
  test.describe(name, () => {
    test.use({ viewport });
    for (const path of ["/", "/login", "/app", "/app/v/R3No-fFeiKs?tab=transcript", "/app/v/worst-case?tab=summary", "/app/settings"]) test.describe(() => {
      if (isPublic(path)) test.use({ storageState: SIGNED_OUT });
      test(`${path} fits and cuts nothing off`, async ({ page }) => {
        await page.goto(path);
        await expect(page.locator("h1").first()).toBeVisible();
        await expectPage(page, path);
        await expect(page.locator(".skeleton, .frame-wait, .card-wait")).toHaveCount(0);
        const lost = await page.evaluate(() => {
          const width = document.documentElement.clientWidth;
          const out = [`page ${document.documentElement.scrollWidth}`].filter(() => document.documentElement.scrollWidth > width);
          for (const el of document.querySelectorAll<HTMLElement>("button, a, input, h1, h2, h3, p, label")) {
            const box = el.getBoundingClientRect();
            if (!box.width || el.closest(".chaps, .vh, [hidden]") || el.classList.contains("vh")) continue; // chapters scroll sideways on purpose
            if (box.left < -1 || box.right > width + 1) out.push(`${el.tagName} ${el.innerText.slice(0, 30)} ${Math.round(box.left)}-${Math.round(box.right)}`);
          }
          return out;
        });
        expect(lost).toEqual([]);
      });
    });
  });
}

test.describe("on a phone", () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  for (const path of ["/", "/login", "/app", "/app/v/R3No-fFeiKs?tab=insights", "/app/v/R3No-fFeiKs?tab=transcript", "/app/v/unwritten", "/app/settings"]) test.describe(() => {
    if (isPublic(path)) test.use({ storageState: SIGNED_OUT });
    test(`${path} has targets a thumb can hit`, async ({ page }) => {
      await page.goto(path);
      await expect(page.locator("h1").first()).toBeVisible();
      await expectPage(page, path);
      await expect(page.locator(".skeleton, .frame-wait, .card-wait")).toHaveCount(0);
      const small = await page.evaluate(() =>
        [...document.querySelectorAll<HTMLElement>("button, a, input:not([type=file]), [role=switch], [role=combobox], [role=slider]")]
          .filter((el) => el.getClientRects().length && !el.closest(".vh, p, [aria-hidden]") && !el.classList.contains("t"))
          .map((el) => [el.closest("label") ?? el, el] as const)
          .map(([target, el]) => ({ name: (el.getAttribute("aria-label") ?? el.innerText).slice(0, 40), height: Math.round(target.getBoundingClientRect().height), width: Math.round(target.getBoundingClientRect().width) }))
          .filter(({ height, width }) => height < 44 || width < 44));
      expect(small).toEqual([]);
    });
  });
});

test("nothing moves for people who ask for less motion", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/app/v/working");
  await expect(page.locator(".skeleton").first()).toBeVisible();
  const moving = await page.evaluate(() =>
    document.getAnimations().filter((a) => Number(a.effect?.getTiming().duration) > 1).length);
  expect(moving).toBe(0);
});
