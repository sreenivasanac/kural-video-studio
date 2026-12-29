/* Screenshot every /states scene at both widths and report what broke. `pnpm dev` first.
   node e2e/states.mjs <out dir> [origin] [only this part of a name] */
import AxeBuilder from "@axe-core/playwright";
import { chromium } from "@playwright/test";
import { mkdirSync, writeFileSync } from "node:fs";

const [out, origin = "http://localhost:5199", only = ""] = process.argv.slice(2);
mkdirSync(out, { recursive: true });
/** Drawn in light as well as dark. */
const LIGHT = ["studio-ready-deck", "studio-rendered-deck", "drawer-changed-side", "car-ready-player", "settings-listening-groups", "settings-storagefull-groups", "studio-rendering-deck", "studio-failed-deck"];
const browser = await chromium.launch({ args: ["--disable-audio-output"] });
const index = await browser.newPage();
await index.goto(`${origin}/states`);
await index.waitForFunction(() => window.SCENES);
const scenes = await index.evaluate(() => window.SCENES);
writeFileSync(`${out}/scenes.json`, JSON.stringify(scenes, null, 1));
await index.close();
const problems = [];
const work = Object.keys(scenes).filter((name) => name.includes(only)).flatMap((name) =>
  [1440, 390].flatMap((width) => ["dark", "light"].filter((theme) => theme === "dark" || LIGHT.includes(name)).map((theme) => ({ name, width, theme }))));

async function shoot({ name, width, theme }) {
  const phone = width === 390;
  const context = await browser.newContext({ viewport: { width, height: phone ? 844 : 900 }, isMobile: phone, hasTouch: phone, deviceScaleFactor: phone ? 2 : 1 });
  const page = await context.newPage();
  const [screen, state, option] = name.split("-");
  const label = `${screen}-${state}${theme === "light" ? "_light" : ""}-${option}-${width}`;
  page.on("pageerror", (error) => problems.push(`${label}: ${error.message}`));
  page.on("console", (message) => message.type() === "error" && !/youtube|twitter|404|500|ERR_|api\/artifacts/.test(message.text() + message.location().url) && problems.push(`${label}: ${message.text().slice(0, 200)}`));
  await page.goto(`${origin}/states?s=${name}&theme=${theme}`);
  await page.waitForLoadState("load");
  await page.waitForTimeout(screen === "studio" || screen === "drawer" ? 3500 : 900);
  const found = await page.evaluate(() => ({
    sideways: document.documentElement.scrollWidth - innerWidth,
    small: matchMedia("(pointer: coarse)").matches
      ? [...document.querySelectorAll(".pace button, .pace a, .car button, .hub a, .hub button, .drawer button, .sel")].filter((el) => { const r = el.getBoundingClientRect(); return r.width && (r.height < 43.5 || r.width < 43.5); }).map((el) => `${el.className || el.tagName} ${el.textContent.slice(0, 20)} ${Math.round(el.getBoundingClientRect().width)}x${Math.round(el.getBoundingClientRect().height)}`)
      : [],
    // A panel that scrolls down also scrolls sideways when its content is too wide, and the page doesn't show it.
    panels: [...document.querySelectorAll(".car-list, .eps, .drawer, .drawer *, .hub, .stage, .companion")].filter((el) => el.scrollWidth > el.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(el).overflowX)).map((el) => `${el.className} ${el.scrollWidth - el.clientWidth}px`),
    transport: [...document.querySelectorAll(".transport button")].map((el) => Math.round(el.getBoundingClientRect().width)).filter((size) => size < 60),
  }));
  if (found.sideways > 0) problems.push(`${label}: ${found.sideways}px sideways scroll`);
  if (found.panels.length) problems.push(`${label}: panel scrolls sideways: ${found.panels.join("; ")}`);
  if (found.small.length) problems.push(`${label}: small targets ${found.small.slice(0, 5).join("; ")}`);
  if (found.transport.length) problems.push(`${label}: transport under 60px`);
  // A phone screen is a page that scrolls, so its picture shows all of it. Car Listen and dialogs fill one screen.
  const whole = phone && !["car", "drawer"].includes(screen) && !["preset", "replace"].includes(state) && option !== "index";
  await page.screenshot({ path: `${out}/${label}.png`, fullPage: whole, animations: "disabled" });
  if (!phone && screen === "studio") {
    const deck = page.locator(".pace");
    if (await deck.count()) await deck.screenshot({ path: `${out}/crop-${label}.png`, animations: "disabled" });
  }
  const { violations } = await new AxeBuilder({ page }).exclude("iframe").analyze();
  for (const v of violations) if (["critical", "serious"].includes(v.impact)) problems.push(`${label}: axe ${v.id} ${v.nodes.slice(0, 3).map((n) => n.target + " " + (n.any[0]?.message ?? "")).join(" | ").slice(0, 400)}`);
  await context.close();
}
await Promise.all(Array.from({ length: 5 }, async () => { while (work.length) await shoot(work.shift()); }));
await browser.close();
console.log(problems.length ? [...new Set(problems)].sort().join("\n") : "Nothing broke");
