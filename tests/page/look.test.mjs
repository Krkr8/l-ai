// Every screen in every style, light and dark, at a desk and on a phone: readable, and usable without a mouse.
import assert from "node:assert/strict";
import { it } from "node:test";
import { change, everyLook, problems } from "./looks.mjs";
import { world } from "./world.mjs";

everyLook("the look", { model: "rich", chats: [6, 4, 2, 8] }, async (w, { small, mode, look }) => {
  const { page } = w;
  const menu = () => small && page.getByRole("button", { name: "Show chats" }).click();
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
  for (const part of ["assistant", "chats"]) {
    await page.evaluate((one) => (location.hash = `#/settings/${one}`), part);
    await page.locator(`#${part}`).waitFor();
    await look(`settings-${part}`);
  }
  await page.evaluate(() => (location.hash = "#/settings/models"));
  await page.getByRole("button", { name: "Add a model" }).click();
  await page.getByRole("button", { name: /^Anthropic/ }).click();
  await page.getByLabel("Key", { exact: true }).fill("wrong");
  await page.getByRole("button", { name: "Connect" }).click();
  await page.getByRole("alert").waitFor();
  await look("add-wrong");
  if (mode === "light") {
    await page.getByLabel("Key", { exact: true }).fill("good");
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
  await change(page, { welcomed: false });
  await page.getByRole("button", { name: "Continue" }).waitFor();
  await look("welcome");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("heading", { name: "Choose a look" }).waitFor();
  await look("welcome-look");
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("heading", { name: "Keep your chats safe" }).waitFor();
  await look("welcome-backup");
  await page.getByRole("button", { name: "Decide later" }).click();
  await page.getByRole("button", { name: "Start" }).waitFor();
  await look("welcome-ready");
  const { model } = await page.evaluate(async () => (await (await fetch("/api/state")).json()).settings);
  await change(page, { model: null });
  await page.getByRole("button", { name: "Download" }).waitFor();
  await look("welcome-model");
  await change(page, { welcomed: true, model });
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
