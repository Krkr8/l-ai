// Scheduled messages, used like a person does: switching one on, changing it, and one that comes at its time.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { choose, shots, until, world } from "./world.mjs";

const to = (page, hash) => page.evaluate((value) => (location.hash = value), hash);
const button = (where, name) => where.getByRole("button", { name, exact: true });
const known = (page) => page.evaluate(() => fetch("/api/state").then((answer) => answer.json()));

describe("today", { concurrency: process.env.CI ? 2 : 4 }, () => {
  it("has examples that are switched on with one click, and can be changed and removed", async (t) => {
    const w = await world(t, { model: "speaks", connectors: { Tasks: "tasks", Mail: "notes" } });
    const { page } = w;
    await button(page, "Today").click();
    const on = page.getByRole("switch", { name: "Morning" });
    assert.equal(await on.getAttribute("aria-checked"), "false");
    assert.deepEqual((await known(page)).scheduled, []);
    await on.click();
    await page.getByText("Morning is on and looks in Tasks").waitFor(); // never in the mail by itself
    await page.getByText(/Next: (today|tomorrow)/).waitFor();
    await page.getByRole("button", { name: /^Morning/ }).click();
    const sheet = page.getByRole("dialog");
    await sheet.getByLabel("Name").fill("Before work");
    for (const day of ["Saturday", "Sunday"]) await sheet.getByLabel(day).uncheck();
    await sheet.getByLabel("Time").fill("06:45");
    await button(sheet, "Save").click();
    await sheet.waitFor({ state: "detached" });
    await page.getByText(/Monday to Friday, 6:45\sAM/).waitFor();
    const [saved] = (await known(page)).scheduled;
    assert.deepEqual([saved.name, saved.days, saved.time], ["Before work", [0, 1, 2, 3, 4], "06:45"]);
    assert.equal(await page.getByRole("switch", { name: "Morning" }).count(), 0); // it is the same one
    await page.getByRole("button", { name: /^Before work/ }).click();
    await button(sheet, "Remove").click();
    await page
      .getByText("Before work is removed")
      .or(page.getByText(/Before work.*removed/))
      .first()
      .waitFor();
    await button(page, "Undo").click();
    await page.getByRole("switch", { name: "Before work" }).waitFor();
    assert.equal((await known(page)).scheduled.length, 1);
    assert.deepEqual(w.problems, []);
  });

  it("shows what it would look up, and lets the person choose something else", async (t) => {
    const w = await world(t, { model: "speaks", connectors: { Tasks: "tasks", Mail: "notes" } });
    const { page } = w;
    await to(page, "#/today");
    await button(page, "New scheduled message").click();
    const sheet = page.getByRole("dialog");
    const wide = await sheet.evaluate((one) => one.scrollWidth - one.clientWidth);
    assert.equal(wide, 0, "everything is inside the window");
    // What is missing is said, one after the other, and the cursor goes there.
    await button(sheet, "Save").click();
    await sheet.getByText("Give the message a name first.").waitFor();
    assert.equal(await sheet.getByLabel("Name").evaluate((one) => one === document.activeElement), true);
    await sheet.getByLabel("Name").fill("Garden");
    assert.equal(await sheet.getByRole("alert").count(), 0);
    await sheet.getByLabel("Time").fill("soon");
    await button(sheet, "Save").click();
    await sheet.getByText(/^Write a time, such as 7:30\sAM/).waitFor();
    await sheet.getByLabel("Time").fill("0205p");
    await sheet.getByLabel("Name").focus();
    assert.match(await sheet.getByLabel("Time").inputValue(), /^2:05\sPM$/);
    await button(sheet, "Save").click();
    await sheet.getByText("Write what it should tell you.").waitFor();
    await sheet.getByLabel("Name").fill("Garden");
    await sheet.getByLabel("What should it tell you?").fill("What is to be done in the garden");
    const tasks = sheet.getByRole("switch", { name: "Tasks" });
    if ((await tasks.getAttribute("aria-checked")) === "false") await tasks.click();
    await sheet.getByRole("button", { name: /List tasks\. / }).click();
    await choose(page, sheet.getByLabel("What it looks up"), "List tasks");
    await sheet.getByLabel("Category").fill("Garden");
    await page.screenshot({ path: `${shots}/m6-lookup.png` });
    await w.orders("In the garden it is [1].");
    await button(sheet, "Save and send one now").click();
    await page.getByRole("heading", { name: "Garden" }).waitFor();
    await page.locator(".reply strong").getByText("Water the tomatoes").waitFor();
    const { calls } = await w.connectors.log();
    assert.deepEqual([calls.length, calls[0].tool, calls[0].values.category], [1, "list_tasks", "Garden"]);
    // It can be asked about like any other chat, and stands in the sidebar only once.
    await w.orders("You asked about it.");
    await w.say("And what about the fence?");
    await page.getByText("You asked about it.").waitFor();
    const seen = (await w.log()).at(-1);
    assert.match(JSON.stringify(seen), /Water the tomatoes/);
    assert.equal(await page.locator("nav").getByText("Today", { exact: true }).count(), 1);
    assert.deepEqual(w.problems, []);
  });

  it("shows a message that was sent by hand, wherever one was reading", async (t) => {
    const w = await world(t, { model: "speaks" });
    const { page } = w;
    await w.orders("Drink some water.");
    await page.evaluate(
      (values) => fetch("/api/scheduled", { method: "POST", body: JSON.stringify(values) }),
      { name: "Reminder", days: [0], time: "04:00", wish: "Remind me to drink some water", lookups: [] },
    );
    const { scheduled } = await known(page);
    const send = () =>
      page.evaluate((id) => fetch(`/api/scheduled/${id}/send`, { method: "POST" }), scheduled[0].id);
    for (let count = 0; count < 9; count++) {
      await send();
      await until(async () => (await known(page)).chats.every((one) => !one.writing));
    }
    await to(page, "#/today");
    const box = page.locator(".conversation");
    const below = () => box.evaluate((one) => one.scrollHeight - one.clientHeight - one.scrollTop);
    await box.hover();
    await page.mouse.wheel(0, -900);
    await page.waitForFunction(() => {
      const one = document.querySelector(".conversation");
      return one.scrollHeight - one.clientHeight - one.scrollTop > 300;
    });
    await to(page, "#/settings/scheduled");
    await page.locator(".schedules button").filter({ hasText: "Reminder" }).click();
    await button(page.getByRole("dialog"), "Save and send one now").click();
    await page.getByRole("dialog").waitFor({ state: "detached" });
    await box.waitFor();
    await page.waitForTimeout(700);
    assert.ok((await below()) < 60, `${await below()} pixels are hidden below`);
    assert.deepEqual(w.problems, []);
  });

  it("shows the end of a message that was tried again without luck", async (t) => {
    const w = await world(t, { model: "speaks", connectors: { Tasks: "tasks" } });
    const { page } = w;
    await w.orders("Good morning.");
    await page.evaluate(
      (values) => fetch("/api/scheduled", { method: "POST", body: JSON.stringify(values) }),
      {
        name: "Custom",
        days: [0],
        time: "04:00",
        wish: "What is due this week?",
        lookups: [{ connector: w.connectors.ids.Tasks }],
      },
    );
    const { scheduled } = await known(page);
    for (let count = 0; count < 3; count++) {
      await page.evaluate((id) => fetch(`/api/scheduled/${id}/send`, { method: "POST" }), scheduled[0].id);
      await until(async () => (await known(page)).chats.every((one) => !one.writing));
    }
    await to(page, "#/today");
    const box = page.locator(".conversation");
    const below = () => box.evaluate((one) => one.scrollHeight - one.clientHeight - one.scrollTop);
    await until(async () => (await below()) < 2, "the end");
    await w.connectors.end();
    await box.hover();
    await page.mouse.wheel(0, -30); // a little, so that the button can still be seen
    await until(async () => (await below()) > 20, "a bit further up");
    await w.reply().hover();
    await button(w.reply(), "Try again").click();
    await page.getByText("Tried again, but nothing came").waitFor({ timeout: 30_000 });
    await page.waitForTimeout(700);
    assert.ok((await below()) < 2, `${await below()} pixels are hidden below`);
  });

  it("explains itself without connectors", async (t) => {
    const w = await world(t, { model: "speaks" });
    const { page } = w;
    await to(page, "#/today");
    await page.getByRole("switch", { name: "Morning" }).click();
    const sheet = page.getByRole("dialog");
    await button(sheet, "Connectors").click();
    await sheet.waitFor({ state: "detached" });
    await page.getByRole("heading", { name: "Connectors" }).waitFor();
    assert.deepEqual((await known(page)).scheduled, []);
    assert.deepEqual(w.problems, []);
  });

  it("leads to the tools that nobody has looked at yet", async (t) => {
    const w = await world(t, { model: "speaks", connectors: { Tasks: "tasks" } });
    const { page } = w;
    await page.evaluate(
      async ([address]) => {
        await fetch("/api/connectors", { method: "POST", body: JSON.stringify({ address, name: "Chores" }) });
      },
      [`${w.connectors.address}/tasks/mcp`],
    );
    const chores = (await known(page)).connectors.find((one) => one.name === "Chores");
    const wish = "Is tomorrow quiet, and how is the weather?";
    await page.evaluate(
      (values) => fetch("/api/scheduled", { method: "POST", body: JSON.stringify(values) }),
      { name: "Both", days: [0], time: "04:00", wish, lookups: [{ connector: chores.id }] },
    );
    await to(page, "#/settings/scheduled");
    await page.getByText("Nothing is looked up in Chores until you have looked at its tools.").waitFor();
    const { scheduled } = await known(page);
    await page.evaluate((id) => fetch(`/api/scheduled/${id}/send`, { method: "POST" }), scheduled[0].id);
    await to(page, "#/today");
    await page.getByText("Look at the tools of Chores first.").waitFor();
    await page.getByText("knows the weather or the news").waitFor();
    await button(page, "Look at its tools").click();
    await page.getByText("Look at what Chores can do.").waitFor();

    // Asked about it in a chat, L-Ai says the same, and leads there too.
    await to(page, "#/");
    await w.say("Which of my chores are overdue?");
    const note = page.locator(".aside", { hasText: "“Chores” waits until you have looked at its tools." });
    await note.getByRole("button", { name: "Look at its tools" }).click();
    await page.getByText("Look at what Chores can do.").waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("never calls a day free when it looks nowhere, and leads to where that is chosen", async (t) => {
    const w = await world(t, { model: "speaks" });
    const { page } = w;
    await w.orders("There is nothing overdue on your calendar right now.");
    await to(page, "#/today");
    await page.getByRole("switch", { name: "Morning" }).click();
    const sheet = page.getByRole("dialog");
    await button(sheet, "Save and send one now").click();
    await page.getByText("This message looks nowhere yet, so L-Ai can't know what is due.").waitFor();
    assert.equal(await page.getByText("nothing overdue").count(), 0);
    await page.screenshot({ path: `${shots}/m10-nowhere.png` });
    await button(page, "Choose where it looks").click();
    await sheet.getByText("Where it looks").waitFor();
    assert.equal(await sheet.getByLabel("Name").inputValue(), "Morning");
    await page.keyboard.press("Escape");
    await to(page, "#/settings/scheduled");
    await page.getByText("Looks nowhere yet. Choose where it looks.").waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("keeps what was entered when its window is closed by accident", async (t) => {
    const w = await world(t, { model: "speaks" });
    const { page } = w;
    await to(page, "#/today");
    await button(page, "New scheduled message").click();
    const sheet = page.getByRole("dialog");
    await page.waitForTimeout(400); // until it stands still
    const top = (await sheet.boundingBox()).y;
    await button(sheet, "Save").click();
    await sheet.getByRole("alert").waitFor();
    await page.waitForTimeout(300);
    assert.equal((await sheet.boundingBox()).y, top, "the window stands still when a line comes");
    await sheet.getByLabel("Name").fill("Garden");
    await sheet.getByLabel("Time").fill("9a");
    await page.mouse.click(5, 400);
    await page.waitForTimeout(300);
    assert.equal(await sheet.getByLabel("Name").inputValue(), "Garden");
    for (const _ of [1, 2]) {
      await page.keyboard.press("Escape");
      await sheet.waitFor({ state: "detached" });
      await page.getByText("Closed without saving").waitFor();
      await button(page, "Go on").click();
      assert.equal(await sheet.getByLabel("Name").inputValue(), "Garden");
      assert.match(await sheet.getByLabel("Time").inputValue(), /^9:00\sAM$/);
    }
    await sheet.getByLabel("What should it tell you?").fill("What grows");
    await button(sheet, "Save").click();
    await sheet.waitFor({ state: "detached" });
    assert.equal(await page.getByText("Closed without saving").count(), 0);
    // Without anything entered, a click beside it is enough.
    await button(page, "New scheduled message").click();
    await sheet.getByLabel("Name").waitFor();
    await page.waitForTimeout(300);
    await page.mouse.click(5, 400);
    await sheet.waitFor({ state: "detached" });
    assert.equal(await page.getByText("Closed without saving").count(), 0);
    assert.deepEqual(w.problems, []);
  });

  it("comes by itself at its time, once, and shows that it is new", { timeout: 110_000 }, async (t) => {
    const w = await world(t, { model: "speaks", connectors: { Tasks: "tasks" }, chats: [2] });
    const { page } = w;
    await w.orders("Start with [1].");
    const soon = new Date(Date.now() + 60_000);
    const time = `${String(soon.getHours()).padStart(2, "0")}:${String(soon.getMinutes()).padStart(2, "0")}`;
    const id = w.connectors.ids.Tasks;
    await page.evaluate(
      (values) => fetch("/api/scheduled", { method: "POST", body: JSON.stringify(values) }),
      {
        ...{ name: "Soon", days: [0, 1, 2, 3, 4, 5, 6], time, wish: "What is on?" },
        lookups: [{ connector: id }],
      },
    );
    const fresh = page.getByRole("img", { name: "Something new" });
    await fresh.waitFor({ state: "attached", timeout: 65_000 });
    const late = Date.now() - new Date(soon).setSeconds(0, 0);
    assert.ok(late < 5_000, `it came ${late} ms after its time`);
    await until(() => w.engine.noticed.length, "the word for the desktop");
    assert.deepEqual(
      [w.engine.noticed[0].title, w.engine.noticed[0].text],
      ["Soon", "Start with Water the tomatoes."],
    );
    await page.getByRole("button", { name: /^Today/ }).click();
    await page.getByRole("heading", { name: "Soon" }).waitFor();
    await fresh.waitFor({ state: "detached" });
    await page.waitForTimeout(1500);
    assert.equal(await page.locator(".reply").count(), 1);
    assert.equal(w.engine.noticed.length, 1);
    assert.deepEqual(w.problems, []);
  });
});
