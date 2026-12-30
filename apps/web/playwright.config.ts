import { defineConfig } from "@playwright/test";

const port = process.env.LUCID_BIND_PORT ?? "8186";
export const DESKTOP = { width: 1440, height: 900 };
export const PHONE = { width: 390, height: 844 };

/** The built app, served by the real API with its real security headers. `pnpm build` first. */
export default defineConfig({
  testDir: "e2e",
  outputDir: "e2e/.data/results",
  timeout: 45_000,
  expect: { timeout: 8_000 },
  fullyParallel: true,
  workers: 4,
  reporter: [["list"]],
  // Without a sound device: tests stay silent, and players keep time even when the device is busy.
  // The service worker belongs to car.spec.ts. Elsewhere it would only hide requests from the tests.
  use: { serviceWorkers: "block", launchOptions: { args: ["--disable-audio-output"] }, baseURL: `http://localhost:${port}`, trace: "retain-on-failure", storageState: "e2e/.data/session.json" },
  webServer: {
    command: "./e2e/serve.sh",
    url: `http://localhost:${port}/api/health`,
    reuseExistingServer: true,
    gracefulShutdown: { signal: "SIGTERM", timeout: 5_000 },
  },
  projects: [
    { name: "sign-in", testMatch: "sign-in.setup.ts", use: { storageState: { cookies: [], origins: [] } } },
    { name: "flows", testMatch: "*.spec.ts", testIgnore: "screens.spec.ts", dependencies: ["sign-in"], use: { viewport: DESKTOP } },
    ...(["dark", "light"] as const).flatMap((theme) =>
      ([["desktop", DESKTOP], ["phone", PHONE]] as const).map(([size, viewport]) => ({
        name: `${theme}-${size}`,
        testMatch: "screens.spec.ts",
        dependencies: ["sign-in"],
        metadata: { theme },
        use: { viewport, isMobile: size === "phone", hasTouch: size === "phone" },
      })),
    ),
    { name: "storage", testMatch: "storage.last.ts", dependencies: ["flows", "dark-desktop", "dark-phone", "light-desktop", "light-phone"], use: { viewport: DESKTOP } },
  ],
});
