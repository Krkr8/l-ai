// The language of the page: changed with one click, kept, and the whole page turned around for Arabic.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { shots, until, world } from "./world.mjs";

const turned = (page) =>
  page.evaluate(() => {
    const { lang } = document.documentElement;
    const dir = getComputedStyle(document.documentElement).direction;
    const side = document.querySelector("nav, aside")?.getBoundingClientRect();
    return { lang, dir, side: side && (side.left > innerWidth / 2 ? "right" : "left") };
  });

describe("the language", { concurrency: process.env.CI ? 2 : 4 }, () => {
  it("changes at once, without losing what was begun, and is there from the first moment", async (t) => {
    const w = await world(t, { model: "echo", chats: [2] });
    const { page, engine } = w;
    await page.getByRole("textbox", { name: "Message" }).fill("Half a thought");
    await page.evaluate(() => (location.hash = "#/settings"));
    await page.getByRole("heading", { name: "Settings" }).waitFor();
    assert.deepEqual(await turned(page), { lang: "en", dir: "ltr", side: "left" });
    await page.getByRole("radio", { name: "العربية" }).click({ force: true });
    await page.getByRole("heading", { name: "الإعدادات" }).waitFor();
    await until(async () => (await turned(page)).side === "right", "the chats on the right");
    assert.equal((await turned(page)).dir, "rtl");
    assert.equal(await page.getByRole("radio", { name: "العربية" }).isChecked(), true);
    assert.equal(
      await page.evaluate(() => document.activeElement?.getAttribute("name")),
      "language",
      "the keyboard stays where it was",
    );
    await page
      .getByRole("button", { name: "إنهاء" })
      .or(page.getByRole("heading", { name: "حول" }))
      .first()
      .scrollIntoViewIfNeeded();
    const down = () =>
      page.evaluate(() =>
        Math.max(...[...document.querySelectorAll("main, main *")].map((one) => one.scrollTop)),
      );
    const before = await down();
    assert.ok(before > 200, `it is ${before} pixels down`);
    await page.getByRole("radio", { name: "English" }).evaluate((one) => one.click());
    await page.getByRole("heading", { name: "Settings" }).waitFor();
    assert.ok(Math.abs((await down()) - before) < 120, `it was ${before} pixels down and is ${await down()}`);
    await page.getByRole("radio", { name: "العربية" }).evaluate((one) => one.click());
    await page.getByRole("heading", { name: "الإعدادات" }).waitFor();
    await page.evaluate(() => (location.hash = "#/"));
    const box = page.getByRole("textbox");
    await until(async () => (await box.inputValue()) === "Half a thought", "the begun message");
    assert.equal(await box.evaluate((one) => getComputedStyle(one).direction), "ltr", "it is English");
    await box.fill("");
    assert.equal(await box.evaluate((one) => getComputedStyle(one).direction), "rtl");
    await page.screenshot({ path: `${shots}/m9-start.png` });

    // Nobody sees a page in the other language first.
    await page.addInitScript(() => {
      window.seen = [];
      new MutationObserver(() => {
        const text = document.querySelector("#app, #root, body")?.textContent?.trim();
        if (text)
          window.seen.push(
            /New chat|Settings/.test(text) ? text : getComputedStyle(document.documentElement).direction,
          );
      }).observe(document, { childList: true, subtree: true });
    });
    await page.reload();
    await page.getByText("عمّ تريد أن نتحدث؟").waitFor();
    assert.deepEqual([...new Set(await page.evaluate(() => window.seen))], ["rtl"]);

    // The page for a computer that is away speaks it too.
    await until(
      () => page.evaluate(() => localStorage.getItem("look")?.includes('"ar"')),
      "the look is kept",
    );
    await page.goto(`${engine.address}/away.html`);
    await page.getByRole("button", { name: "إعادة المحاولة" }).waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("is German from the first moment, also in what the engine says", async (t) => {
    const w = await world(t, { model: "echo", chats: [2], page: { locale: "de-AT" } });
    const { page, engine } = w;
    await page.getByText("Worüber möchtest du sprechen?").waitFor();
    assert.deepEqual(await turned(page), { lang: "de", dir: "ltr", side: "left" });
    await page.getByRole("button", { name: "Einstellungen" }).click();
    await page.getByRole("heading", { name: "Einstellungen" }).waitFor();
    await page.getByRole("radio", { name: "Deutsch" }).click({ force: true });
    await until(
      () => page.evaluate(() => localStorage.getItem("look")?.includes('"de"')),
      "the look is kept",
    );
    // What the engine says itself is in German too.
    const { own } = await page.evaluate(async () => {
      const { connectors } = await (await fetch("/api/state")).json();
      return { own: connectors.map((one) => one.name) };
    });
    assert.ok(own.includes("Wetter") && own.includes("Erinnerungen"), own.join());
    await page.goto(`${engine.address}/away.html`);
    await page.getByRole("button", { name: "Noch einmal versuchen" }).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.lang), "de");
    assert.deepEqual(w.problems, []);
  });

  it("follows the system until something else is chosen", async (t) => {
    const w = await world(t, { model: "echo", page: { locale: "ar-IQ" } });
    const { page } = w;
    await page.getByText("عمّ تريد أن نتحدث؟").waitFor();
    await page.evaluate(() => (location.hash = "#/settings"));
    await page.getByRole("radio", { name: "English" }).click({ force: true });
    await page.getByRole("heading", { name: "Settings" }).waitFor();
    await until(async () => (await turned(page)).side === "left", "the chats on the left");
    await page.reload();
    await page.getByRole("heading", { name: "Settings" }).waitFor();
    assert.deepEqual(w.problems, []);
  });
});
