// Small things that decide whether L-Ai feels calm: where the focus goes, what moves, and what is said while waiting.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { choose, shots, until, world } from "./world.mjs";

const to = (page, hash) => page.evaluate((value) => (location.hash = value), hash);
const button = (where, name) => where.getByRole("button", { name, exact: true });
const box = (page) => page.getByLabel("Message", { exact: true });
const settings = async (page) =>
  page.evaluate(async () => (await (await fetch("/api/state")).json()).settings);

describe("polish", { concurrency: process.env.CI ? 2 : 6 }, () => {
  it("lets one write after New chat, on the start page too", async (t) => {
    const { page, problems } = await world(t, { model: "echo" });
    for (const start of [
      () =>
        page
          .locator("nav")
          .getByRole("button", { name: /^New chat/ })
          .click(),
      () => page.keyboard.press("Control+Shift+O"),
    ]) {
      await page.evaluate(() => document.activeElement?.blur());
      await start();
      await until(
        () => box(page).evaluate((one) => one === document.activeElement),
        "the box to have the focus",
      );
      await page.keyboard.type("Hello ");
    }
    assert.equal(await box(page).inputValue(), "Hello Hello ");
    assert.deepEqual(problems, []);
  });

  it("shows what the Tab key reaches whole", async (t) => {
    const { page, problems } = await world(t, { model: "echo", connectors: { Tasks: "tasks" } });
    await page.setViewportSize({ width: 1000, height: 420 });
    await to(page, "#/settings");
    await page.locator(".settings h2").first().waitFor();
    const hidden = () =>
      page.evaluate(async () => {
        await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
        const at = document.activeElement;
        const around = at?.closest(".settings")?.getBoundingClientRect();
        if (!around) return null; // the Tab key has left the page
        const { top, bottom, height } = at.getBoundingClientRect();
        if (height > around.height || (top >= around.top && bottom <= around.bottom)) return "";
        return `${at.tagName} ${at.getAttribute("aria-label") ?? at.textContent}: ${top}-${bottom}`;
      });
    for (const name of ["General", "Models", "Connectors", "Chats and backup"]) {
      await button(page.locator(".pages"), name).click();
      await page.locator(".settings button").first().focus();
      for (const key of ["Tab", "Shift+Tab"]) {
        let reached = 0;
        for (; reached < 80; reached++) {
          await page.keyboard.press(key);
          const what = await hidden();
          if (what === null) break;
          assert.equal(what, "", name);
        }
        assert.ok(reached > 8, `${key} went over ${reached} in ${name}`);
        if (key === "Tab") await page.locator(".settings button:visible, .settings input").last().focus();
      }
    }
    assert.deepEqual(problems, []);
  });

  it("opens every window with the focus where typing starts", async (t) => {
    const w = await world(t, { model: "echo", connectors: { Tasks: "tasks" } });
    const { page } = w;
    await button(page, "New project").first().click();
    await page.getByRole("dialog").waitFor();
    await page.keyboard.type("Garden");
    assert.equal(await page.getByRole("dialog").getByLabel("Name").inputValue(), "Garden");
    // The keys for the page behind it do nothing, and Ctrl+A stays inside.
    const before = page.url();
    await page.keyboard.press("Control+Shift+O");
    await page.keyboard.press("Control+K");
    assert.equal(page.url(), before);
    assert.equal(await page.getByRole("dialog").count(), 1);
    await page.keyboard.press("Enter");
    await page.getByRole("heading", { name: "Garden" }).waitFor();

    await to(page, "#/today");
    await button(page, "New scheduled message").click();
    await until(
      () => page.evaluate(() => document.activeElement?.matches(".scheduling input[maxlength]")),
      "the name to have the focus",
    );
    // The buttons are in reach, however long the window is.
    await page.setViewportSize({ width: 1000, height: 560 });
    const save = await button(page.getByRole("dialog"), "Save").boundingBox();
    const sheet = await page.getByRole("dialog").boundingBox();
    assert.ok(save.y + save.height <= sheet.y + sheet.height, "Save can be seen");
    await page.waitForTimeout(250);
    await page.screenshot({ path: `${shots}/m10-schedule-low.png` });
    await page.keyboard.press("Escape");
    // Without a field for words, nothing in it is chosen: Enter must not close it.
    await to(page, "#/settings/models");
    await button(page, "Add a model").click();
    await page.getByRole("dialog").waitFor();
    assert.equal(await page.evaluate(() => document.activeElement?.getAttribute("role")), "dialog");
    assert.deepEqual(w.problems, []);
  });

  it("selects only what there is to read", async (t) => {
    const w = await world(t, { model: "echo", chats: [2] });
    const { page } = w;
    await page.locator(".side .chat .open").first().click();
    await page.locator(".reply").first().waitFor();
    await page.evaluate(() => document.activeElement?.blur());
    await page.keyboard.press("Control+A");
    const text = await page.evaluate(() => getSelection().toString());
    assert.match(text, /balcony/);
    assert.doesNotMatch(text, /New chat|Settings/);
    assert.deepEqual(w.problems, []);
  });

  it("uses another model for one chat, and for all only when asked", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    const usual = (await settings(page)).model;
    const pick = async (name) => {
      await page.locator(".picker-button").click();
      await page.getByRole("option", { name, exact: true }).click();
    };
    await pick("rich");
    await page.getByRole("button", { name: "Model: rich" }).waitFor();
    assert.equal((await settings(page)).model, usual);
    await w.say("hello");
    await w.finished();
    await page.getByRole("button", { name: "Model: rich" }).waitFor();
    await page.locator(".side .entry").first().click();
    await page.getByRole("button", { name: "Model: echo" }).waitFor();
    await pick("rich");
    await page.getByRole("button", { name: "Model: rich" }).click();
    await page.screenshot({ path: `${shots}/m10-habit.png` });
    await button(page, "Use it for all new chats").click();
    await until(async () => (await settings(page)).model !== usual, "the new habit");
    await page.getByRole("button", { name: "Model: rich" }).click();
    assert.equal(await button(page, "Use it for all new chats").count(), 0);
    assert.deepEqual(w.problems, []);
  });

  it("moves no chat away from under the pointer", async (t) => {
    const w = await world(t, { model: "echo", chats: [2, 2, 2] });
    const { page } = w;
    const names = () => page.locator(".side .chat .one").allInnerTexts();
    const before = await names();
    const last = page.locator(".side .chat .open").last();
    await last.click();
    await page.locator(".reply").first().waitFor();
    await box(page).focus();
    await page.keyboard.type("One more");
    await page.keyboard.press("Enter"); // the pointer still rests on the list
    await page.getByText("You said: One more").waitFor();
    await w.finished();
    assert.deepEqual(await names(), before);
    await page.mouse.move(700, 300);
    await until(async () => (await names())[0] === before.at(-1), "the order to follow");
    assert.deepEqual(w.problems, []);
  });

  it("says why nothing comes, without moving anything", async (t) => {
    const w = await world(t, { model: "patient" });
    const { page } = w;
    await w.say("hello");
    const reply = page.locator(".reply");
    await reply.waitFor();
    const before = await reply.boundingBox();
    assert.equal(await reply.getByText("Reading before it answers").count(), 0);
    await reply.getByText("Reading before it answers").waitFor();
    assert.deepEqual(await reply.boundingBox(), before);
    await page.screenshot({ path: `${shots}/m10-reading.png` });
    await page.getByText("I had to read a lot.").waitFor();
    await w.finished();
    assert.equal(await reply.getByText("Reading before it answers").count(), 0);
    assert.deepEqual(w.problems, []);
  });

  it("has lists and hints of its own", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await box(page).hover();
    await page.getByRole("button", { name: "Attach files" }).hover();
    await page.locator(".tip").getByText("Attach files").waitFor();
    await page.screenshot({ path: `${shots}/m10-tip.png` });
    await page.mouse.move(600, 60);
    await page.locator(".tip").waitFor({ state: "detached" });
    assert.equal(await page.locator("[title]").count(), 0);

    await to(page, "#/settings/models");
    const rest = page.getByLabel("Free the memory when unused for");
    await rest.click();
    await page.getByRole("option").first().waitFor();
    await page.screenshot({ path: `${shots}/m10-list.png` });
    await page.keyboard.press("Escape");
    await page.getByRole("option").first().waitFor({ state: "detached" });
    await rest.focus();
    await page.keyboard.press("Enter");
    await page.locator("[role=option][data-highlighted]").waitFor();
    await page.keyboard.press("End");
    await page.locator("[role=option][data-highlighted]:last-child").waitFor();
    await page.keyboard.press("Enter");
    await until(async () => (await settings(page)).rest_after === 0, "the choice made with the keys");
    await choose(page, rest, "30 minutes");
    await until(async () => (await settings(page)).rest_after === 30, "the choice made with the pointer");
    const room = page.getByLabel("Room for a chat");
    assert.equal(await room.textContent(), "Best choice");
    await choose(page, room, "About 100 pages");
    await until(async () => (await settings(page)).room === 32_768, "more room");
    await page.screenshot({ path: `${shots}/room-for-a-chat.png` });
    assert.deepEqual(w.problems, []);
  });

  it("says what is missing for a connector, and where an address leads", async (t) => {
    const w = await world(t, { model: "echo", connectors: {} });
    const { page } = w;
    await to(page, "#/settings/connectors");
    await button(page, "Add a connector").click();
    const sheet = page.getByRole("dialog");
    await sheet.getByLabel("Address").fill("https://example.org/mcp");
    await button(sheet, "Connect").click();
    await sheet.getByText("Give the connector a name first.").waitFor();
    await page.keyboard.type("Tasks");
    assert.equal(await sheet.getByLabel("Name", { exact: true }).inputValue(), "Tasks");
    assert.equal(await sheet.getByRole("alert").count(), 0);
    await page.keyboard.press("Escape");

    await to(page, "#/settings/models");
    await button(page, "Add a model").click();
    await sheet.getByRole("button", { name: /^Another address/ }).click();
    const leaves = sheet.getByText("What you write to these models leaves this computer");
    await sheet.getByLabel("Address").fill("http://localhost:8080/v1");
    assert.equal(await leaves.count(), 0);
    await sheet.getByLabel("Address").fill("https://models.example.org/v1");
    await leaves.waitFor();
    await page.screenshot({ path: `${shots}/m10-leaves.png` });
    assert.deepEqual(w.problems, []);
  });

  it("goes through the first start with the keyboard", async (t) => {
    const w = await world(t, { fresh: true });
    const { page } = w;
    // The usual page doesn't show even for a moment, however long the engine takes to answer.
    let answer;
    await page.route("**/api/state", async (route) => {
      await new Promise((done) => (answer = done));
      await route.continue();
    });
    await page.reload();
    await until(() => answer, "the page to ask");
    await page.waitForTimeout(200);
    assert.equal(await page.locator("h1, textarea").count(), 0);
    answer();
    await page.getByLabel("Name", { exact: true }).waitFor();
    await page.keyboard.press("Enter");
    await page.getByRole("heading", { name: "Choose a look" }).waitFor();
    await page.getByText("Language", { exact: true }).waitFor();
    // Another language doesn't lead back to the beginning.
    await page.getByRole("radio", { name: "العربية" }).click({ force: true });
    await page.getByRole("heading", { name: "اختر المظهر" }).waitFor();
    await page.waitForTimeout(400); // the old page fades away
    await page.getByRole("radio", { name: "English" }).click({ force: true });
    await page.getByRole("heading", { name: "Choose a look" }).waitFor();
    await page.screenshot({ path: `${shots}/m10-first-look.png` });
    await button(page, "Back").click();
    const name = page.getByLabel("Name", { exact: true });
    await name.waitFor();
    await page.keyboard.type("Nova"); // it is selected, so this takes its place
    assert.equal(await name.inputValue(), "Nova");
    await page.keyboard.press("Enter");
    await page.getByRole("heading", { name: "Choose a look" }).waitFor();
    await page.keyboard.press("Enter");
    await page
      .getByRole("button", { name: /Later|Not now|Without/ })
      .or(button(page, "Back"))
      .first()
      .waitFor();
    assert.equal(await page.getByRole("heading", { name: "Choose a look" }).count(), 0);
    assert.deepEqual(w.problems, []);
  });

  it("keeps long names inside the page, and a way back from the activity", async (t) => {
    const w = await world(t, { model: "echo", chats: [2] });
    const { page } = w;
    await page.evaluate(async () => {
      const ask = (method, path, body) =>
        fetch(`/api${path}`, { method, body: JSON.stringify(body) }).then((answer) => answer.json());
      const { project } = await ask("POST", "/projects", { name: "Garden" });
      const { chats } = await (await fetch("/api/state")).json();
      const title = "A very long name that goes on and on ".repeat(5).trim();
      await ask("PATCH", `/chats/${chats[0].id}`, { project: project.id, title });
      location.hash = `#/project/${project.id}`;
    });
    await page.locator(".project .rows .one").waitFor();
    const wide = await page.locator(".project").evaluate((one) => one.scrollWidth - one.clientWidth);
    assert.equal(wide, 0);
    await to(page, "#/activity");
    await page.getByRole("heading", { name: "Activity" }).waitFor();
    await page.getByRole("main").getByRole("button", { name: "Connectors" }).click();
    await page.getByRole("heading", { name: "Connectors" }).waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("says what is missing and what went wrong, instead of a grey button or nothing", async (t) => {
    const w = await world(t, { model: "echo", chats: [2] });
    const { page } = w;
    const sheet = page.getByRole("dialog");
    await button(page, "New project").first().click();
    await button(sheet, "Create").click();
    await sheet.getByText("Give the project a name first.").waitFor();
    await page.keyboard.type("Garden"); // the cursor is there already
    assert.equal(await sheet.getByRole("alert").count(), 0);
    await page.keyboard.press("Escape");

    await to(page, "#/settings/models");
    await button(page, "Add a model").click();
    await sheet.getByRole("button", { name: /^Another address/ }).click();
    await button(sheet, "Connect").click();
    await sheet.getByText("Enter the address first.").waitFor();
    await page.keyboard.press("Escape");

    await to(page, "#/settings/connectors");
    await button(page, "Add a connector").first().click();
    await sheet.getByLabel("Address").waitFor();
    await page.waitForTimeout(400); // until it stands still
    const tall = (await sheet.boundingBox()).height;
    await sheet.getByLabel("Address").fill("http://local");
    assert.equal((await sheet.boundingBox()).height, tall, "nothing moves at the first letter");
    await page.keyboard.press("Escape");

    await sheet.waitFor({ state: "detached" });
    await page.route(/\/api\/search/, (route) => route.fulfill({ status: 500, body: "" }));
    await page.keyboard.press("Control+K");
    await page.keyboard.type("balcony");
    await page.getByText("The search didn't work. Try it once more.").waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("goes on in a kept draft where it ended", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await box(page).fill("Water the");
    await page.waitForTimeout(700); // drafts are kept a moment later
    await page.reload();
    await until(async () => (await box(page).inputValue()) === "Water the", "the draft");
    await page.keyboard.type(" plants");
    assert.equal(await box(page).inputValue(), "Water the plants");
    assert.deepEqual(w.problems, []);
  });

  it("begins anew when the computer has another version since then, and keeps what was typed", async (t) => {
    const { page, engine } = await world(t, { model: "echo" });
    // A page can't read what another version says, so nothing of it may be shown.
    let version = "";
    await page.route("**/api/state", async (route) => {
      const answer = await route.fetch();
      await route.fulfill({
        response: answer,
        json: { ...(await answer.json()), ...(version && { version }) },
      });
    });
    let loads = 0;
    page.on("load", () => loads++);
    await box(page).fill("Half a thought");
    // Started again with the same version: the page goes on as it is.
    await engine.end();
    await engine.start();
    await page.waitForTimeout(3000);
    assert.equal(loads, 0);
    version = "99.0.0";
    await engine.end();
    await engine.start();
    await until(() => loads, "the page to begin anew");
    await box(page).waitFor();
    assert.equal(await box(page).inputValue(), "Half a thought");
    await page.waitForTimeout(1500);
    assert.equal(loads, 1);
  });

  it("puts a file with a long name at the edge, like the words", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    const name = `${"notes about the balcony and everything on it ".repeat(4).trim()}.txt`;
    await page
      .locator(".box input[type=file]")
      .setInputFiles([{ name, mimeType: "text/plain", buffer: Buffer.from("Basil") }]);
    await page.getByRole("button", { name: /^Remove / }).waitFor();
    await w.say("Read it");
    await w.finished();
    const [file, words] = await Promise.all(
      [".sent .chip", ".said .bubble"].map((one) => page.locator(one).first().boundingBox()),
    );
    assert.ok(Math.abs(file.x + file.width - words.x - words.width) < 2, "both end at the same edge");
    // Each chat has its own model, and the way to make it the usual one is there too.
    await page.locator(".picker-button").click();
    await page.getByRole("option", { name: "rich", exact: true }).click();
    await page.locator(".picker-button").click();
    await page.getByRole("button", { name: "Use it for all new chats" }).click();
    await until(async () => /rich$/.test((await settings(page)).model), "the usual model");
    assert.deepEqual(w.problems, []);
  });
});
