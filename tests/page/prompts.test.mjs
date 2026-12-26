// Texts that people use again and again.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { shots, until, world } from "./world.mjs";

const button = (where, name) => where.getByRole("button", { name, exact: true });
const save = (page, name, text) =>
  page.evaluate(
    (values) => fetch("/api/prompts", { method: "POST", body: JSON.stringify(values) }).then((one) => one.ok),
    { name, text },
  );

describe("saved prompts", { concurrency: process.env.CI ? 2 : 4 }, () => {
  it("are chosen with a slash and a few letters", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await save(page, "Shorter", "Say this in half the words:\n");
    await save(page, "Kind answer", "Write a kind answer to this:\n");
    await save(page, "بريد", "اكتب ردًا مهذبًا:");
    const box = page.getByRole("textbox", { name: "Message" });
    const rows = page.getByRole("listbox", { name: "Saved prompts" }).getByRole("option");
    const chosen = page.locator('.prompts [aria-selected="true"]');
    await box.fill("/");
    await rows.nth(3).waitFor();
    assert.equal(await rows.count(), 4, "all three, and making a new one");
    await page.screenshot({ path: `${shots}/prompts.png` });
    await page.keyboard.press("ArrowUp");
    assert.match(await chosen.innerText(), /New saved prompt/);
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("ArrowDown");
    assert.match(await chosen.innerText(), /Shorter/);
    assert.equal(await box.getAttribute("aria-activedescendant"), await chosen.getAttribute("id"));

    // Its name counts before its words.
    await page.keyboard.type("answer");
    assert.equal(await rows.count(), 1);
    await page.keyboard.press("Enter");
    assert.equal(await box.inputValue(), "Write a kind answer to this:\n");
    assert.equal(await rows.count(), 0);
    await page.keyboard.type("Are you coming?");
    await page.keyboard.press("Enter");
    await page.locator(".bubble").getByText("Are you coming?").waitFor();
    await w.finished();

    // Letters with and without marks are the same.
    await box.fill("/ردا");
    await rows.first().click();
    assert.equal(await box.inputValue(), "اكتب ردًا مهذبًا:");
    assert.ok(await box.evaluate((area) => area === document.activeElement));
    assert.deepEqual(w.problems, []);
  });

  it("don't get in the way of a path", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await save(page, "Home", "What can I do at home?");
    const box = page.getByRole("textbox", { name: "Message" });
    const list = page.getByRole("listbox");
    await box.fill("/home");
    await list.waitFor();
    await page.keyboard.press("Escape");
    await list.waitFor({ state: "detached" });
    await page.keyboard.type("/anna/notes.txt");
    assert.equal(await list.count(), 0);
    await page.keyboard.press("Enter");
    await page.locator(".bubble").getByText("/home/anna/notes.txt").waitFor();
    await box.fill("/etc/hosts");
    assert.equal(await list.count(), 0, "nothing fits");
    await box.fill("1/2");
    assert.equal(await list.count(), 0);
    await box.fill("/h");
    await list.waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("are made, changed and deleted in a window of their own", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    const box = page.getByRole("textbox", { name: "Message" });
    await box.fill("/");
    await page.getByRole("option", { name: "New saved prompt" }).waitFor();
    await page.keyboard.press("Enter");
    const sheet = page.getByRole("dialog");
    await button(sheet, "Save").click();
    await sheet.getByText("It needs a name and a text.").waitFor();
    await sheet.getByLabel("Name").fill("Shorter");
    await sheet.getByLabel("Text").fill("In half the words:");
    await sheet.screenshot({ path: `${shots}/prompt-sheet.png` });
    await button(sheet, "Save").click();
    await sheet.waitFor({ state: "detached" });
    assert.equal(await box.inputValue(), "");

    await page.evaluate(() => (location.hash = "#/settings/prompts"));
    const section = page.locator("#prompts");
    await section.getByText("Shorter").click();
    await sheet.getByLabel("Text").fill("In one sentence:");
    await button(sheet, "Save").click();
    await section.getByText("In one sentence:").waitFor();
    await section.screenshot({ path: `${shots}/prompts-settings.png` });
    await section.getByText("Shorter").click();
    await button(sheet, "Delete").click();
    await section.getByText("Shorter").waitFor({ state: "detached" });
    await button(page, "Undo").click();
    await section.getByText("In one sentence:").waitFor();
    await until(async () => (await section.locator("li").count()) === 1, "the one that came back");
    assert.deepEqual(w.problems, []);
  });
});
