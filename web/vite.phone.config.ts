import { defineConfig } from "vite";

/** The page that a phone opens from the web, see `scripts/build-phone.mjs`. */
export default defineConfig({
  root: "phone",
  base: "./",
  build: {
    target: "es2023",
    outDir: "../../dist-phone",
    emptyOutDir: true,
    assetsInlineLimit: 0,
    modulePreload: { polyfill: false },
  },
});
