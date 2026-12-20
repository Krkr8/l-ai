// What the tests of the look have in common: every style, light and dark, at a desk and on a phone.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { describe, it } from "node:test";
import { shots, world } from "./world.mjs";

const axe = createRequire(import.meta.url).resolve("axe-core/axe.min.js");
const styles = ["graphite", "onyx", "emerald", "burgundy", "petrol", "cognac"];
const phone = { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true };

/** Serious findings only, with what they are about. */
export async function problems(page) {
  // The page forbids scripts from elsewhere, so this one comes in through the browser's own door.
  if (!(await page.evaluate(() => "axe" in window))) {
    const { readFileSync } = await import("node:fs");
    await page.evaluate(readFileSync(axe, "utf8"));
  }
  const { violations } = await page.evaluate(() =>
    window.axe.run(document, { runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"] }),
  );
  return violations
    .filter(({ impact }) => impact === "serious" || impact === "critical")
    .flatMap(({ id, nodes }) => nodes.map((node) => `${id}: ${node.target} ${node.any[0]?.message ?? ""}`));
}

/** Takes a picture of a screen once it stands still, and checks that it can be read. */
export const looker = (page, size, style, mode) => async (name) => {
  if (name === "menu") await page.getByRole("menu").waitFor();
  await page.waitForTimeout(280);
  await page
    .waitForFunction(
      () =>
        document
          .getAnimations()
          .every((one) => one.playState !== "running" || one.effect.getComputedTiming().endTime > 5000),
      null,
      { timeout: 1500 },
    )
    .catch(() => {});
  await page.screenshot({ path: `${shots}/look-${size}-${style}-${mode}-${name}.png` });
  assert.deepEqual(await problems(page), [], `${name}, ${mode}`);
};

/** Switches between light and dark and the like, as another device would. */
export const change = (page, what) =>
  page.evaluate((value) => fetch("/api/settings", { method: "PATCH", body: JSON.stringify(value) }), what);

/** [plan] can also be a function that makes it for one test. The whole test for every style, light and dark, at a desk and on a phone. */
export function everyLook(what, plan, walk) {
  for (const [size, options] of Object.entries({ desk: {}, phone }))
    describe(`${what}, ${size}`, { concurrency: process.env.CI ? 2 : 6 }, () => {
      for (const style of styles)
        it(style, { timeout: 120_000 }, async (t) => {
          const { settings, ...more } = typeof plan === "function" ? await plan(t) : plan;
          const w = await world(t, { ...more, settings: { ...settings, style }, page: options });
          for (const mode of ["light", "dark"]) {
            await change(w.page, { mode });
            await w.page.locator(`html[data-mode=${mode}]`).waitFor();
            await w.page.waitForTimeout(300);
            await walk(w, { small: size === "phone", mode, look: looker(w.page, size, style, mode) });
          }
          assert.deepEqual(w.problems, []);
        });
    });
}
