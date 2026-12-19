import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

/** KaTeX names each font in three formats. Every browser this app can run in reads the first one. */
const onlyWoff2: Plugin = {
  name: "only-woff2",
  enforce: "pre",
  transform: (code, id) =>
    id.includes("katex") && id.endsWith(".css")
      ? code.replace(/,url\([^)]+\.(?:woff|ttf)\) format\("[a-z]+"\)/g, "")
      : undefined,
};

export default defineConfig({
  plugins: [react(), onlyWoff2],
  // The engine forbids inline scripts and data: modules, so nothing may be inlined.
  build: { target: "es2023", assetsInlineLimit: 0, modulePreload: { polyfill: false } },
  test: { environment: "jsdom", setupFiles: ["vitest.setup.ts"] },
});
