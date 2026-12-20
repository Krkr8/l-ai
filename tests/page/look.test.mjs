// Every screen in every style, light and dark, at a desk and on a phone: readable, and usable without a mouse.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { describe, it } from "node:test";
import { shots, world } from "./world.mjs";

const axe = createRequire(import.meta.url).resolve("axe-core/axe.min.js");
const styles = ["graphite", "onyx", "emerald", "burgundy", "petrol", "cognac"];
const phone = { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true };

/** Serious findings only, with what they are about. */
async function problems(page) {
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

for (const [size, options] of Object.entries({ desk: {}, phone }))
  describe(`the look, ${size}`, { concurrency: process.env.CI ? 2 : 6 }, () => {
    for (const style of styles)
      it(style, { timeout: 120_000 }, async (t) => {
        const w = await world(t, { model: "rich", chats: [6, 4, 2, 8], settings: { style }, page: options });
        const { page } = w;
        const small = size === "phone";
        const menu = () => small && page.getByRole("button", { name: "Show chats" }).click();
        const change = (what) =>
          page.evaluate(
            (value) => fetch("/api/settings", { method: "PATCH", body: JSON.stringify(value) }),
            what,
          );
        for (const mode of ["light", "dark"]) {
          await change({ mode });
          await page.locator(`html[data-mode=${mode}]`).waitFor();
          await page.waitForTimeout(300);
          const look = async (name) => {
            if (name === "menu") await page.getByRole("menu").waitFor();
            await page.waitForTimeout(280);
            await page
              .waitForFunction(
                () =>
                  document
                    .getAnimations()
                    .every(
                      (one) => one.playState !== "running" || one.effect.getComputedTiming().endTime > 5000,
                    ),
                null,
                { timeout: 1500 },
              )
              .catch(() => {});
            await page.screenshot({ path: `${shots}/look-${size}-${style}-${mode}-${name}.png` });
            assert.deepEqual(await problems(page), [], `${name}, ${mode}`);
          };
          await page.evaluate(() => (location.hash = "#/"));
          await look("start");
          await w.say("Show me everything you can write");
          await page.locator(".reply").waitFor();
          await w.finished();
          await look("chat");
          await page.locator(".conversation").evaluate((one) => (one.scrollTop = 0));
          await look("chat-top");
          if (small) {
            await menu();
            await look("chats");
            await page.keyboard.press("Escape");
          }
          await page.locator(".top .title").click();
          await look("menu");
          await page.keyboard.press("Escape");
          await page.keyboard.press("Control+k");
          await look("search");
          await page.keyboard.press("Escape");
          await page.locator("[role=dialog]").waitFor({ state: "detached" });
          await page.evaluate(() => (location.hash = "#/settings"));
          await look("settings");
          await page.evaluate(() => (location.hash = "#/settings/models"));
          await page.getByRole("button", { name: "Add a model" }).click();
          await page.getByRole("button", { name: /^Anthropic/ }).click();
          await page.getByLabel("Key").fill("wrong");
          await page.getByRole("button", { name: "Connect" }).click();
          await page.getByRole("alert").waitFor();
          await look("add-wrong");
          if (mode === "light") {
            await page.getByLabel("Key").fill("good");
            await page.getByRole("button", { name: "Connect" }).click();
          } else await page.keyboard.press("Escape");
          await page.getByRole("dialog").waitFor({ state: "detached" });
          await look("models");
          await page.getByRole("button", { name: "Add a model" }).click();
          await look("add");
          await page.keyboard.press("Escape");
          await page.getByRole("dialog").waitFor({ state: "detached" });
          await page.evaluate(() => (location.hash = "#/"));
          await page.getByRole("button", { name: /^Model: / }).click();
          await look("picker");
          await page.keyboard.press("Escape");
          await change({ welcomed: false });
          await page.getByRole("button", { name: "Continue" }).waitFor();
          await look("welcome");
          await page.getByRole("button", { name: "Continue" }).click();
          await page.getByRole("heading", { name: "Choose a look" }).waitFor();
          await look("welcome-look");
          await page.getByRole("button", { name: "Continue" }).click();
          await page.getByRole("button", { name: "Start" }).waitFor();
          await look("welcome-ready");
          const { model } = await page.evaluate(
            async () => (await (await fetch("/api/state")).json()).settings,
          );
          await change({ model: null });
          await page.getByRole("button", { name: "Download" }).waitFor();
          await look("welcome-model");
          await change({ welcomed: true, model });
        }
        assert.deepEqual(w.problems, []);
      });
  });

it("the check for readable text notices a pale one", async (t) => {
  const w = await world(t, { model: "echo" });
  assert.deepEqual(await problems(w.page), []);
  await w.page.evaluate(() => document.querySelector(".start h1").style.setProperty("color", "#bbb"));
  assert.match(String(await problems(w.page)), /color-contrast: h1/);
});

it("everything can be done with the keyboard", async (t) => {
  const w = await world(t, { model: "echo", chats: [2, 2] });
  const { page } = w;
  await page.keyboard.type("Hello from the keyboard");
  await page.keyboard.press("Enter");
  await page.getByText("You said: Hello from the keyboard").waitFor();
  await page.keyboard.press("Control+k");
  await page.keyboard.type("shady");
  await page.keyboard.press("Enter");
  await page.locator(".top").getByText("Plants for a shady balcony").waitFor();
  await page.locator(".top .title").focus();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Enter"); // Rename is the first
  await page.locator(".top .name").waitFor();
  await page.keyboard.press("Control+a");
  await page.keyboard.type("Balcony");
  await page.keyboard.press("Enter");
  await page.locator(".side").getByText("Balcony").waitFor();
  await page.keyboard.press("Control+Shift+o");
  await page.getByText("What would you like to talk about?").waitFor();
  assert.equal(await page.evaluate(() => document.activeElement.ariaLabel), "Message");
  assert.deepEqual(w.problems, []);
});

it("a deleted chat comes back with undo, and a pinned one goes to the top", async (t) => {
  const w = await world(t, { model: "echo", chats: [2, 2, 2] });
  const { page } = w;
  const row = page.locator(".side .chat").last();
  await row.click({ button: "right" });
  await page.getByRole("menuitem", { name: "Pin", exact: true }).click();
  await page.getByRole("heading", { name: "Pinned" }).waitFor();
  assert.match(await page.locator(".side .chat").first().textContent(), /shady balcony/);
  await page.locator(".side .chat").first().click({ button: "right" });
  await page.getByRole("menuitem", { name: "Delete" }).click();
  await page.getByText("Chat deleted").waitFor();
  assert.equal(await page.locator(".side .chat").count(), 2);
  await page.getByRole("button", { name: "Undo" }).click();
  await page.locator(".top").getByText("Plants for a shady balcony").waitFor();
  assert.equal(await page.locator(".side .chat").count(), 3);
});

it("starts in the chosen colours and never flashes another one", async (t) => {
  const w = await world(t, {
    model: "echo",
    settings: { style: "emerald", mode: "dark" },
    page: { colorScheme: "light" },
  });
  const page = await w.context.newPage();
  await page.addInitScript(() => {
    window.seen = [];
    const look = () => {
      if (document.body) window.seen.push(getComputedStyle(document.documentElement).backgroundColor);
      requestAnimationFrame(look);
    };
    look();
  });
  await page.goto(w.engine.address);
  await page.getByLabel("Message", { exact: true }).waitFor();
  await page.waitForTimeout(400);
  const seen = [...new Set(await page.evaluate(() => window.seen))];
  assert.deepEqual(seen, ["rgb(12, 26, 20)"]);
  // A change fades: there are colours in between.
  await page.evaluate(() => {
    window.seen = [];
    fetch("/api/settings", { method: "PATCH", body: '{"style":"burgundy"}' });
  });
  await page.waitForTimeout(500);
  const faded = [...new Set(await page.evaluate(() => window.seen))];
  assert.equal(faded.at(-1), "rgb(27, 12, 17)");
  assert.ok(faded.length > 4, String(faded));
});
