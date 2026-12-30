import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { createHash } from "node:crypto";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

/** The files public/sw.js keeps so the app opens without a connection. Every script, style and font of the
 *  build is about 1 MB, so there is no list of pages to keep in step. */
const offlineList: Plugin = {
  name: "lucid-offline-list",
  enforce: "post",
  generateBundle(_, bundle) {
    const built = Object.keys(bundle).filter((file) => /\.(js|css|woff2)$/.test(file)).sort();
    const page = bundle["index.html"];
    const version = createHash("sha256").update(built.join()).update(page?.type === "asset" ? page.source : "").digest("hex").slice(0, 16);
    const files = ["index.html", "theme.js", "icon.svg", "icon-512.png", "manifest.webmanifest", ...built].map((file) => `/${file}`);
    this.emitFile({ type: "asset", fileName: "sw-manifest.json", source: JSON.stringify({ version, files }) });
  },
};

export default defineConfig({
  plugins: [react(), tailwindcss(), offlineList],
  // Every font is a file: the page's security policy and `no-transform` caching stay simple.
  build: { assetsInlineLimit: 0 },
  server: { proxy: { "/api": "http://127.0.0.1:8085" } },
  test: { environment: "jsdom", globals: true, include: ["src/**/*.test.{ts,tsx}"] },
});
