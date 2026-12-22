// Backups: made with one click, restored on another computer after a look at what is in them, and broken files refused.
import assert from "node:assert/strict";
import { readdirSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { describe, it } from "node:test";
import { shots, world } from "./world.mjs";

const settings = async (page) => {
  await page.evaluate(() => (location.hash = "#/settings/backup"));
  await page.getByRole("heading", { name: "Backup" }).waitFor();
};

describe("backups", { concurrency: process.env.CI ? 1 : 2 }, () => {
  it("are made here and restored on another computer", async (t) => {
    const first = await world(t, { model: "echo", chats: [4, 2, 6] });
    await settings(first.page);
    const section = first.page.locator("#backup");
    await section.getByRole("button", { name: "Make a backup now" }).click();
    await section.getByText(/^Saved as “L-Ai backup \d{4}-\d\d-\d\d \d\d\.\d\d\.zip”\.$/).waitFor();
    await section.getByRole("button", { name: "Show in folder" }).waitFor();
    await section.scrollIntoViewIfNeeded();
    await section.screenshot({ path: `${shots}/m10-backup.png` });
    const folder = join(first.engine.data, "Documents", "L-Ai backups");
    const [made] = readdirSync(folder);
    assert.match(made, /^L-Ai backup .*\.zip$/);

    const second = await world(t, { model: "echo", chats: [2] });
    const { page } = second;
    await settings(page);
    await page.locator("#backup input[type=file]").setInputFiles(join(folder, made));
    const sheet = page.getByRole("dialog", { name: "Restore a backup" });
    await sheet.getByText(/^Made on .* with L-Ai \d/).waitFor();
    const counted = await sheet.locator(".counts div").allInnerTexts();
    assert.deepEqual(
      counted.map((one) => one.replace(/\s+/g, " ")),
      ["Chats 3", "Messages 12"],
    );
    await sheet.getByText("Settings you never changed, such as the look, come from the backup").waitFor();
    await page.screenshot({ path: `${shots}/m10-restore.png` });
    await sheet.getByRole("button", { name: "Restore", exact: true }).click();
    await sheet.getByText("The backup was restored.").waitFor();
    await sheet.getByRole("button", { name: "Done" }).click();
    await page.getByRole("dialog").waitFor({ state: "detached" });
    // The chats are there, next to the one that was here before.
    await page.evaluate(() => (location.hash = "#/"));
    await page.locator(".side .chat").nth(3).waitFor();
    assert.equal(await page.locator(".side .chat").count(), 4, "the restored chats are in the list");
    // Once more: nothing new.
    await settings(page);
    await page.locator("#backup input[type=file]").setInputFiles(join(folder, made));
    await sheet.getByRole("button", { name: "Restore", exact: true }).click();
    await sheet.getByText("Everything in this backup is here already. Nothing was added.").waitFor();
    await sheet.getByRole("button", { name: "Done" }).click();
    assert.deepEqual(first.problems, []);
    assert.deepEqual(second.problems, []);
  });

  it("asks a restored connector what it can do before it is used", async (t) => {
    const first = await world(t, { model: "echo", connectors: { Tasks: "tasks" } });
    await settings(first.page);
    await first.page.getByRole("button", { name: "Make a backup now" }).click();
    await first.page
      .locator("#backup")
      .getByText(/^Saved as/)
      .waitFor();
    const folder = join(first.engine.data, "Documents", "L-Ai backups");
    const { page, problems } = await world(t, { model: "echo" });
    await settings(page);
    await page.locator("#backup input[type=file]").setInputFiles(join(folder, readdirSync(folder)[0]));
    const sheet = page.getByRole("dialog", { name: "Restore a backup" });
    await sheet.getByRole("button", { name: "Restore", exact: true }).click();
    await sheet.getByText("The backup was restored.").waitFor();
    await sheet.getByRole("button", { name: "Done" }).click();
    await page.evaluate(() => (location.hash = "#/settings/connectors"));
    await page
      .locator("#connectors")
      .getByRole("button", { name: /^Tasks/ })
      .click();
    await page.getByRole("button", { name: "Look at its tools" }).click();
    const tools = page.getByRole("dialog", { name: "Tasks" });
    await tools.getByRole("switch", { name: "List tasks" }).waitFor();
    assert.equal(await tools.locator(".tools").getByRole("switch").count(), 8);
    assert.equal(await tools.getByText("It offers no tools").count(), 0);
    await tools.getByRole("button", { name: "Use it like this" }).click();
    await page.getByText("Tasks is ready").waitFor();
    assert.deepEqual(problems, []);
  });

  it("refuses a file that isn't one, and changes nothing", async (t) => {
    const { page, engine, problems } = await world(t, { model: "echo", chats: [2] });
    await settings(page);
    const broken = join(engine.data, "..", "holiday photos.zip");
    writeFileSync(broken, "PK\u0003\u0004 not a backup at all");
    await page.locator("#backup input[type=file]").setInputFiles(broken);
    const sheet = page.getByRole("dialog", { name: "Restore a backup" });
    await sheet.getByRole("alert").getByText("This file isn't an L-Ai backup, or it is damaged.").waitFor();
    await sheet.getByRole("button", { name: "Close", exact: true }).last().click();
    assert.deepEqual(problems, []);
  });

  it("says plainly when the data can't be read, keeps it, and leads to a backup", async (t) => {
    const { page, engine, problems } = await world(t, { model: "echo", chats: [2] });
    await engine.end();
    for (const ending of ["", "-wal", "-shm"]) rmSync(join(engine.data, `l-ai.db${ending}`), { force: true });
    writeFileSync(join(engine.data, "l-ai.db"), `SQLite format 3\0${"x".repeat(5000)}`);
    await page.goto(await engine.start());
    const sheet = page.getByRole("dialog", { name: "Your data couldn't be read" });
    await sheet.getByText(/[\\/]damaged[\\/]l-ai .*\.db$/).waitFor();
    await page.screenshot({ path: `${shots}/m10-damaged.png` });
    await sheet.getByRole("button", { name: "Restore a backup" }).click();
    await page.getByRole("dialog").waitFor({ state: "detached" });
    await page.getByRole("heading", { name: "Backup" }).waitFor();
    await page.reload();
    await page.getByRole("heading", { name: "Backup" }).waitFor();
    assert.equal(await page.getByRole("dialog").count(), 0, "it is said once");
    assert.equal(readdirSync(join(engine.data, "damaged")).length, 1);
    assert.deepEqual(problems, []);
  });

  it("saves a chat as Markdown", async (t) => {
    const { page, engine, problems } = await world(t, { model: "echo", chats: [4] });
    await page.locator(".side .chat").first().click({ button: "right" });
    await page.getByRole("menuitem", { name: "Save as Markdown" }).click();
    await page.getByText(/^Saved in Downloads as “.+\.md”$/).waitFor();
    await page.getByRole("status").getByRole("button", { name: "Show in folder" }).waitFor();
    const [saved] = readdirSync(join(engine.data, "Downloads"));
    assert.match(saved, /\.md$/);
    assert.deepEqual(problems, []);
  });
});
