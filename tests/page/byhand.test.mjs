// What a person who used L-Ai for the first time stumbled over.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { shots, until, world } from "./world.mjs";

const to = (page, hash) => page.evaluate((value) => (location.hash = value), hash);
const button = (where, name) => where.getByRole("button", { name, exact: true });
const box = (page) => page.getByLabel("Message", { exact: true });
const focused = (page) => page.evaluate(() => document.activeElement?.getAttribute("aria-label"));

describe("by hand", { concurrency: process.env.CI ? 2 : 7 }, () => {
  it("types into the message that is being changed", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await w.say("How are tides made");
    await w.finished();
    await page.locator(".said").hover();
    await button(page, "Edit").click();
    await page.keyboard.type(" and why?", { delay: 15 });
    assert.equal(await page.getByLabel("Edit your message").inputValue(), "How are tides made and why?");
    assert.equal(await box(page).inputValue(), "");
    assert.deepEqual(w.problems, []);
  });

  it("does nothing with the second click of a double click", async (t) => {
    const w = await world(t, { model: "doer", connectors: { Tasks: "tasks" } });
    const { page } = w;
    await w.say(
      ["soil", "seeds"].map((one) => `call tasks_create_task {"title": "Buy ${one}"}`).join(" and\n"),
    );
    const cards = page.locator("section.action");
    await cards.nth(1).waitFor();
    // As WebKit does it: the other button is a new place, so the counting begins anew.
    const click = (one) =>
      one.evaluate((it) => it.dispatchEvent(new MouseEvent("click", { bubbles: true, detail: 1 })));
    await click(button(cards.nth(0), "Do it"));
    await page.waitForTimeout(100);
    await click(button(cards.nth(1), "Do it"));
    await cards.nth(0).getByText("Done in Tasks").waitFor();
    await page.waitForTimeout(700);
    await cards.nth(1).getByText("Do this in Tasks?").waitFor();
    assert.equal((await w.connectors.log()).calls.length, 1);
    await button(cards.nth(1), "Do it").click();
    await cards.nth(1).getByText("Done in Tasks").waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("shows what would be removed, and looks different then", async (t) => {
    const w = await world(t, { model: "doer", connectors: { Tasks: "tasks" } });
    const { page } = w;
    await w.say('What is there?\ncall tasks_list_tasks {}\ncall tasks_delete_task {"id": 11}');
    const card = page.locator("section.action").last();
    await card.getByText("Remove this from Tasks?").waitFor();
    await card.getByText("Tasks says about this: Deletes a task for good.").waitFor();
    const { tasks } = await w.connectors.log();
    const name = tasks.find((one) => one.id === 11).title;
    await card.getByText(name).waitFor();
    await page.screenshot({ path: `${shots}/m10-remove.png` });
    const colour = (one) => one.evaluate((it) => getComputedStyle(it).backgroundColor);
    assert.notEqual(await colour(button(card, "Remove it")), await colour(page.locator(".round")));
    await button(card, "Remove it").click();
    await card.getByText("Done in Tasks").waitFor();
    assert.equal(await card.getByText("Deletes a task for good.").count(), 0);
    assert.deepEqual(w.problems, []);
  });

  it("keeps what was typed, also when it is started again", async (t) => {
    const w = await world(t, { model: "echo", chats: [2, 2] });
    const { page } = w;
    await box(page).fill("For a new chat");
    await page
      .getByRole("link", { name: "How tides work" })
      .or(page.getByRole("button", { name: "How tides work" }))
      .first()
      .click();
    await page.locator(".said").first().waitFor();
    await box(page).fill("For this chat");
    await w.engine.end("SIGKILL");
    await page.goto(await w.engine.start().then((login) => `${login}${new URL(page.url()).hash}`));
    await page.locator(".said").first().waitFor();
    assert.equal(await box(page).inputValue(), "For this chat");
    await to(page, "#/");
    await page.getByRole("heading", { level: 1 }).waitFor();
    assert.equal(await box(page).inputValue(), "For a new chat");
    await box(page).fill("");
    await page.reload();
    await page.getByRole("heading", { level: 1 }).waitFor();
    assert.equal(await box(page).inputValue(), "");
    assert.deepEqual(w.problems, []);
  });

  it("goes on with writing after a model was chosen", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await page.locator(".picker-button").click();
    await page.keyboard.type("slow");
    await page.keyboard.press("Enter");
    await until(async () => (await focused(page)) === "Message", "the message box");
    await page.keyboard.type("Hello");
    assert.equal(await box(page).inputValue(), "Hello");
    assert.deepEqual(w.problems, []);
  });

  it("draws no frame around a chat that was clicked", async (t) => {
    const w = await world(t, { model: "echo", chats: [4] });
    const { page } = w;
    await page.locator("nav .chat").first().click();
    await page.locator(".said").first().waitFor();
    const frame = () => page.locator(".conversation").evaluate((it) => getComputedStyle(it).outlineStyle);
    await page.locator(".conversation").click({ position: { x: 5, y: 60 } });
    await page.keyboard.press("ArrowDown");
    assert.equal(await frame(), "none");
    // Whoever came with the keyboard sees where they are.
    await box(page).focus();
    await page.keyboard.press("Shift+Tab");
    await until(async () => {
      if ((await frame()) === "solid") return true;
      await page.keyboard.press("Shift+Tab");
    }, "the frame");
    assert.deepEqual(w.problems, []);
  });
});
