// The settings are several pages. Every address of a section leads to the page it is on.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { until, world } from "./world.mjs";

const button = (within, name) => within.getByRole("button", { name, exact: true });
const to = (page, hash) => page.evaluate((where) => (location.hash = where), hash);
const PAGES = {
  General: ["look", "keys"],
  Assistant: ["assistant", "prompts", "scheduled"],
  Models: ["models"],
  Connectors: ["connectors"],
  "Chats and backup": ["chats", "backup"],
  "Other devices": ["devices"],
  "Version and updates": ["about"],
};
const open = (page) => page.locator(".pages [aria-current=page]").textContent();
const there = (page) => page.locator(".settings section[id]").evaluateAll((all) => all.map((one) => one.id));
const plan = { model: "echo", connectors: { Tasks: "tasks" } };
const phone = { viewport: { width: 390, height: 700 }, hasTouch: true, isMobile: true };

describe("the settings", { concurrency: process.env.CI ? 2 : 4 }, () => {
  it("are on several pages, and Back leaves them at once", async (t) => {
    const { page, problems } = await world(t, plan);
    await button(page.locator(".side"), "Settings").click();
    const names = await page.locator(".pages button").allTextContents();
    assert.deepEqual(names, Object.keys(PAGES));
    for (const [name, parts] of Object.entries(PAGES)) {
      await button(page.locator(".pages"), name).click();
      await page.locator(`#${parts[0]}`).waitFor();
      assert.equal(await open(page), name);
      const found = await there(page);
      for (const part of parts) assert.ok(found.includes(part), `${part} is under ${name}`);
      for (const [other, its] of Object.entries(PAGES))
        if (other !== name) for (const part of its) assert.ok(!found.includes(part), `${part} is not`);
    }
    await page.reload();
    await page.locator("#about").waitFor();
    await page.goBack();
    await until(async () => !(await page.locator(".settings").count()), "the page before");
    assert.deepEqual(problems, []);
  });

  for (const [size, options] of Object.entries({ window: { viewport: { width: 1280, height: 500 } }, phone }))
    it(`lead to each section by its address, ${size}`, async (t) => {
      const { page, problems } = await world(t, { ...plan, page: options });
      for (const [name, parts] of Object.entries(PAGES))
        for (const part of parts) {
          if (part === "keys" && size === "phone") continue; // there are no keys
          await to(page, `#/settings/${part}`);
          await page.locator(`#${part}`).waitFor();
          assert.equal(await open(page), name, part);
          const seen = () =>
            page.evaluate((id) => {
              const title = document.querySelector(`#${id} h2`).getBoundingClientRect();
              const row = document.querySelector(".pages").getBoundingClientRect();
              const now = document.querySelector(".pages [aria-current]").getBoundingClientRect();
              const free = innerWidth < 1120 ? row.bottom : 0;
              return (
                title.top >= free && title.bottom <= innerHeight && now.left >= 0 && now.right <= innerWidth
              );
            }, part);
          await until(seen, `${part} and the name of its page can be seen`);
        }
      await to(page, "#/settings/nothing-like-this");
      await page.locator("#look").waitFor();
      assert.equal(await open(page), "General");
      assert.deepEqual(problems, []);
    });
});
