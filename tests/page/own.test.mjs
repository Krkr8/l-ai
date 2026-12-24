// The tools that L-Ai brings along, used like a person does: files, reminders, the calendar, sums, the weather.
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, it } from "node:test";
import { shots, until, world } from "./world.mjs";

const to = (page, hash) => page.evaluate((value) => (location.hash = value), hash);
const card = (page) => page.locator("section.action").last();
const button = (where, name) => where.getByRole("button", { name, exact: true });
const shoot = async (page, name) => {
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${shots}/${name}.png` });
};

describe("L-Ai's own tools", { concurrency: process.env.CI ? 2 : 4 }, () => {
  it("save a file only after a yes, where the person wants it", async (t) => {
    const w = await world(t, { model: "doer", connectors: {} });
    const { page } = w;
    const folder = mkdtempSync(join(tmpdir(), "l-ai-saved-"));
    t.after(() => rmSync(folder, { recursive: true, force: true }));
    await to(page, "#/connector/l-ai-save");
    await button(page, "Change").click();
    const sheet = page.getByRole("dialog");
    await sheet.getByLabel("Folder or file").fill(folder);
    await button(sheet, "Use this folder").click();
    await sheet.waitFor({ state: "detached" });
    await page.getByText(folder).waitFor();
    await to(page, "#/");
    const text = "# Shopping\n\n- Bread\n- Olives";
    const wish = `call save_file ${JSON.stringify({ name: "shopping.md", text })}`;
    await w.say(wish);
    await card(page).getByText("Save this file?").waitFor();
    await card(page).getByText(`It is saved in ${folder}.`).waitFor();
    await card(page).getByText("Olives").waitFor();
    await shoot(page, "own-save");
    assert.throws(() => readFileSync(join(folder, "shopping.md")));
    await button(card(page), "Save").click();
    await card(page).getByText(`Saved in ${folder}`, { exact: true }).waitFor();
    assert.equal(readFileSync(join(folder, "shopping.md"), "utf8").trim(), text);
    await w.finished();
    await w.say(wish);
    await button(card(page), "No").click();
    await card(page).getByText("Not done, because you said no.").waitFor();
    await w.finished();
    assert.deepEqual(w.problems, []);
  });

  it("remind on time, once more a little later, and can be removed", async (t) => {
    const w = await world(t, {
      model: "doer",
      connectors: {},
      reminders: [["Take the bread out", 16]],
    });
    const { page } = w;
    await w.orders('call set_reminder {"text": "Water the plants", "in_minutes": 20}');
    await w.say("Remind me in 20 minutes to water the plants");
    await card(page).getByText("The reminder is set").waitFor();
    await w.finished();
    await shoot(page, "own-reminder-set");
    await to(page, "#/connector/l-ai-reminders");
    const list = page.locator(".reminders li");
    await list.nth(1).waitFor();
    assert.deepEqual(await list.locator(".one").allInnerTexts(), ["Take the bread out", "Water the plants"]);
    await shoot(page, "own-reminders");
    await list.nth(1).getByRole("button").click();
    await list.nth(1).waitFor({ state: "detached" });
    // On another device too, and gone from there as soon as it was read here.
    const other = await w.open();
    const said = (where) => where.locator(".reminded").getByText("Take the bread out");
    await said(page).waitFor({ timeout: 20_000 });
    await said(other).waitFor();
    await shoot(page, "own-reminded");
    await until(
      () => w.engine.noticed.some((one) => one.text === "Take the bread out"),
      "the desktop is told",
    );
    await button(page, "In 10 minutes").click();
    await said(other).waitFor({ state: "detached" });
    assert.equal(await list.count(), 1);
    assert.deepEqual(w.problems, []);
  });

  it("look into the calendar through a link that nobody sees again", async (t) => {
    const w = await world(t, { model: "doer", connectors: {}, settings: { keys_in_file: true } });
    const { page } = w;
    await to(page, "#/connector/l-ai-calendar");
    await page.getByText("No calendar linked yet").waitFor();
    assert.equal(await page.getByRole("switch").count(), 0, "nothing to switch on without a link");
    await button(page, "Enter the link").click();
    const sheet = page.getByRole("dialog");
    const enter = async (link) => {
      await sheet.getByLabel("Private link").fill(link);
      await button(sheet, "Use this link").click();
    };
    await enter("my calendar");
    await sheet.getByText("This isn't the link of a calendar").waitFor();
    await enter(`${w.connectors.address}/calendar/nothing.ics`);
    await sheet.getByText("There is no calendar at this link any more").waitFor();
    await shoot(page, "own-calendar-link");
    await enter(`${w.connectors.address}/calendar/home.ics`);
    await sheet.waitFor({ state: "detached" });
    assert.equal(await page.locator("[id$=-on]").getAttribute("aria-checked"), "true");
    assert.ok(!(await page.content()).includes("home.ics"), "the link is a secret");
    await page.locator("[id$=-local]").click();
    await shoot(page, "own-calendar");
    await to(page, "#/");
    await w.orders('call look_at_calendar {"from": "today", "to": "in 7 days"}');
    await w.say("What is in my calendar this week?");
    await w.finished();
    await page.locator(".lookup").last().getByRole("button").first().click();
    await page.getByText("Dentist").first().waitFor();
    // The scheduled messages can look there as well.
    await to(page, "#/today");
    await page.getByRole("switch").first().click();
    await until(
      async () => /Calendar|التقويم/.test(await page.locator(".schedules li, .notice").allInnerTexts()),
      "a scheduled message that looks into the calendar",
    );
    await shoot(page, "own-scheduled");
    await to(page, "#/connector/l-ai-calendar");
    await button(page, "Remove").click();
    await page.getByText("No calendar linked yet").waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("work out sums, tell the weather and offer the small download", async (t) => {
    const w = await world(t, { model: "doer", connectors: {} });
    const { page } = w;
    await w.orders('call work_out {"sum": "1234 * 56.7"}');
    await w.say("What is 1234 times 56.7?");
    await w.finished();
    await page.locator(".lookup").last().getByRole("button").first().click();
    await page.getByText("69967.8").first().waitFor();
    await w.orders('call look_at_weather {"place": "Basra"}');
    await w.say("What is the weather in Basra?");
    await page.locator(".lookup").nth(1).getByRole("button").first().click();
    await page.locator(".lookup").nth(1).locator(".answer").waitFor();
    await w.finished();
    await shoot(page, "own-lookups");
    await shoot(page, "own-lookups");
    await to(page, "#/activity");
    await page.getByText("Look up the weather").waitFor();
    await to(page, "#/settings/connectors");
    const rows = page.locator(".connectors").first().locator("li");
    await rows.nth(11).waitFor();
    assert.equal(await rows.count(), 12);
    await page.locator("#connectors").screenshot({ path: `${shots}/own-list.png` });
    await rows.nth(11).getByRole("button").click();
    await page.getByText("Needs a small download first").waitFor();
    assert.equal(await page.getByRole("switch").count(), 0);
    await button(page, "Download").waitFor();
    await shoot(page, "own-programs");
    assert.deepEqual(w.problems, []);
  });
});
