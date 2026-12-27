// What people do with their chats besides talking in them.
import assert from "node:assert/strict";
import { readdirSync } from "node:fs";
import { join } from "node:path";
import { describe, it } from "node:test";
import { shots, world } from "./world.mjs";

const button = (where, name) => where.getByRole("button", { name, exact: true });

describe("chats", { concurrency: process.env.CI ? 2 : 4 }, () => {
  it("can all be saved as text files", async (t) => {
    const { page, engine, problems } = await world(t, { model: "echo", chats: [4, 2, 6] });
    await page.evaluate(() => (location.hash = "#/settings/chats"));
    const section = page.locator("#chats");
    await button(section, "Save all chats").click();
    await section.getByText(/^3 chats saved in Downloads as “L-Ai chats \d{4}-\d\d-\d\d\.zip”\.$/).waitFor();
    await button(section, "Show in folder").waitFor();
    const [made] = readdirSync(join(engine.data, "Downloads"));
    assert.match(made, /^L-Ai chats .*\.zip$/);
    await section.screenshot({ path: `${shots}/export-all.png` });
    assert.deepEqual(problems, []);
  });

  it("go to the archive and stay findable", async (t) => {
    const { page, problems } = await world(t, { model: "echo", chats: [4, 2, 6] });
    const side = page.locator(".side");
    const name = (await side.locator(".chat .open").first().innerText()).trim();
    await side.locator(".chat").first().click({ button: "right" });
    await page.getByRole("menuitem", { name: "Archive", exact: true }).click();
    await page.getByText("Chat archived. You can still find it").waitFor();
    await side.getByText(name, { exact: true }).waitFor({ state: "detached" });
    await button(page, "Undo").click();
    await side.getByText(name, { exact: true }).waitFor();

    await side.locator(".chat").first().click({ button: "right" });
    await page.getByRole("menuitem", { name: "Archive", exact: true }).click();
    await side.getByText(name, { exact: true }).waitFor({ state: "detached" });
    await page.keyboard.press("Control+k");
    await page.getByRole("combobox").fill(name);
    const found = page.getByRole("option").filter({ hasText: "Archive," });
    await found.click();
    await page.locator("main header").getByText("Archive", { exact: true }).waitFor();
    // Whoever goes on with it isn't done with it.
    await page.getByRole("textbox", { name: "Message" }).fill("One more thing");
    await page.keyboard.press("Enter");
    await side.getByText(name, { exact: true }).waitFor();
    assert.deepEqual(problems, []);
  });

  it("that are temporary leave nothing behind", async (t) => {
    const { page, problems } = await world(t, { model: "echo", chats: [2, 2] });
    const side = page.locator(".side");
    const box = page.getByRole("textbox", { name: "Message" });
    const stored = () => page.evaluate(() => JSON.stringify(localStorage));
    // Whoever thinks of it after writing takes along what is written.
    await box.fill("A walrus");
    await page
      .locator("input[type=file]")
      .first()
      .setInputFiles({
        name: "bath.txt",
        mimeType: "text/plain",
        buffer: Buffer.from("It is full."),
      });
    await page.locator(".chip").waitFor();
    assert.ok((await stored()).includes("walrus"));
    await button(page, "Temporary chat").click();
    await page.getByRole("heading", { name: "Temporary chat" }).waitFor();
    assert.equal(await button(page, "Temporary chat").getAttribute("aria-pressed"), "true");
    assert.equal(await box.inputValue(), "A walrus");
    assert.equal(await page.locator(".chip").count(), 1);
    assert.ok(!(await stored()).includes("walrus"));
    await box.fill("A walrus in the bath");
    assert.ok(!(await stored()).includes("walrus"), "what is typed there isn't kept either");
    await page.keyboard.press("Enter");
    const row = side
      .locator("section", { has: page.getByRole("heading", { name: "Temporary" }) })
      .locator(".chat");
    await row.getByText("A walrus in the bath").waitFor();
    await page.locator(".reply").first().waitFor();
    assert.equal(await side.locator(".chat").count(), 3);

    // It is still there after a look at something else, and not among the others.
    await box.fill("The walrus sings");
    await page.evaluate(() => {
      location.hash = "#/chats";
    });
    await page.getByRole("heading", { name: "All chats" }).waitFor();
    assert.equal(await page.locator(".many li").count(), 2);
    await page.keyboard.press("Control+k");
    await page.getByRole("combobox").fill("walrus");
    await page.getByText("Nothing matches “walrus”.").waitFor();
    await page.keyboard.press("Escape");
    await row.locator(".open").click();
    assert.equal(await box.inputValue(), "The walrus sings");
    assert.ok(!(await stored()).includes("walrus"));

    await button(page.locator("main header"), "End").click();
    await row.waitFor({ state: "detached" });
    await page.getByRole("heading", { name: "What would you like to talk about?" }).waitFor();
    assert.equal(await button(page, "Temporary chat").getAttribute("aria-pressed"), "false");
    const there = await page.evaluate(async () => JSON.stringify(await (await fetch("/api/deleted")).json()));
    assert.ok(!there.includes("walrus"), "it can't be restored");
    assert.deepEqual(problems, []);
  });

  it("that are temporary can be kept", async (t) => {
    const { page, problems } = await world(t, { model: "echo", chats: [2] });
    const side = page.locator(".side");
    await page.keyboard.press("Control+k");
    await page.getByRole("combobox").fill("temporary");
    await page.getByRole("option", { name: "Temporary chat" }).click();
    await page.getByRole("heading", { name: "Temporary chat" }).waitFor();
    await page.getByRole("textbox", { name: "Message" }).fill("Worth keeping");
    await page.keyboard.press("Enter");
    await button(page.locator("main header"), "Keep").click();
    await page.getByText("This chat is now in your list").waitFor();
    await side.getByRole("heading", { name: "Temporary" }).waitFor({ state: "detached" });
    assert.equal(await side.locator(".chat").count(), 2);
    await page.locator("main header .title[aria-haspopup]").waitFor();
    assert.deepEqual(problems, []);
  });

  it("can be changed several at once", async (t) => {
    const { page, problems } = await world(t, { model: "echo", chats: [4, 2, 6, 2, 2] });
    await page.evaluate(() =>
      fetch("/api/projects", { method: "POST", body: JSON.stringify({ name: "Garden" }) }),
    );
    await page.locator(".project-row").waitFor();
    await page.locator(".side").getByRole("button", { name: "All chats" }).click();
    await page.getByRole("heading", { name: "All chats" }).waitFor();
    const rows = page.locator(".many li");
    assert.equal(await rows.count(), 5);
    const names = (await rows.locator(".two > .one:first-child").allInnerTexts()).map((one) => one.trim());
    for (const button of await page.locator(".several button").all()) assert.ok(await button.isDisabled());
    await rows.nth(0).getByRole("checkbox").check();
    await rows.nth(2).getByRole("checkbox").check();
    await page.getByText("2 chosen").waitFor();
    await page.screenshot({ path: `${shots}/all-chats.png` });

    // Moved, and back again.
    await button(page.locator(".several"), "Move to").click();
    await page.getByRole("menuitem", { name: "Garden" }).click();
    await page.getByText("2 chats moved").waitFor();
    await rows.nth(0).getByText("Garden").waitFor();
    assert.equal(await rows.getByText("Garden").count(), 2);
    await button(page, "Undo").click();
    await rows.getByText("Garden").first().waitFor({ state: "detached" });

    // Into the archive, where only they are.
    await rows.nth(1).getByRole("checkbox").check();
    await button(page.locator(".several"), "Archive").click();
    await page.getByText("1 chat is in the archive").waitFor();
    assert.equal(await rows.count(), 4);
    await page.getByRole("radio", { name: "Archive" }).check({ force: true });
    await rows.getByText(names[1], { exact: true }).waitFor();
    assert.equal(await rows.count(), 1);
    await rows.getByRole("checkbox").check();
    await button(page.locator(".several"), "Take out of the archive").click();
    await page.getByText("The archive is empty.").waitFor();
    await page.getByRole("radio", { name: "Chats" }).check({ force: true });

    // What the words hide isn't deleted.
    await page.getByRole("checkbox", { name: "Choose all" }).check();
    await page.getByText("5 chosen").waitFor();
    await page.getByRole("searchbox").fill(names[4]);
    await page.getByText("1 chosen").waitFor();
    await button(page.locator(".several"), "Delete").click();
    await page.getByText("Chat deleted").waitFor();
    await page.getByRole("searchbox").fill("");
    await rows.nth(3).waitFor();
    assert.equal(await rows.count(), 4);
    await button(page, "Undo").click();
    await rows.nth(4).waitFor();
    assert.deepEqual(problems, []);
  });

  it("can be found and restored after they were deleted, or are gone for good", async (t) => {
    const w = await world(t, { model: "echo", chats: [2, 2, 2] });
    const { page } = w;
    const rows = page.locator(".side .chat");
    const names = await rows.allTextContents();
    for (const _ of [1, 2]) {
      await rows.first().click({ button: "right" });
      await page.getByRole("menuitem", { name: "Delete", exact: true }).click();
      await page.getByText("Chat deleted").waitFor();
    }
    await button(page, "Settings").click();
    await button(page, "Chats and backup").click();
    await button(page, "Show deleted").click();
    await page.getByRole("heading", { name: "Recently deleted" }).waitFor();
    const gone = page.locator(".deleted li");
    await gone.nth(1).waitFor();
    const listed = await gone.allTextContents();
    assert.ok(listed[0].startsWith(names[1]) && listed[1].startsWith(names[0]), "the newest is on top");
    await gone.first().getByText("Chat, 7 days left").waitFor();
    await page.screenshot({ path: `${shots}/deleted.png` });

    await gone.nth(1).getByRole("button", { name: "Restore" }).click();
    await gone.nth(1).waitFor({ state: "detached" });
    assert.equal(await rows.count(), 2);
    await page.getByRole("status").getByRole("button", { name: "Open" }).click();
    await page.locator(".top").getByText(names[0]).waitFor();

    await page.goBack();
    await gone
      .first()
      .getByRole("button", { name: `Delete “${names[1]}” for good` })
      .click();
    const sheet = page.getByRole("dialog");
    await button(sheet, "Cancel").click();
    assert.equal(await gone.count(), 1);
    await button(page, "Delete all for good").click();
    await sheet.getByText("Delete everything here for good?").waitFor();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${shots}/deleted-sure.png` });
    await button(sheet, "Delete for good").click();
    await page.getByText("Nothing was deleted in the last 7 days.").waitFor();
    assert.equal(await rows.count(), 2);
    assert.deepEqual(w.problems, []);
  });

  it("deleted elsewhere are listed at once, and so are projects", async (t) => {
    const w = await world(t, { model: "echo", chats: [2] });
    const { page } = w;
    await page.evaluate(() => (location.hash = "#/deleted"));
    await page.getByText("Nothing was deleted").waitFor();
    const call = (method, path, body) =>
      page.evaluate(
        async ([method, path, body]) =>
          (await fetch(`/api${path}`, { method, body: body && JSON.stringify(body) })).json(),
        [method, path, body],
      );
    const { project } = await call("POST", "/projects", { name: "Garden" });
    await call("DELETE", `/projects/${project.id}`);
    await page.locator(".deleted li").getByText("Garden").waitFor();
    await page.locator(".deleted li").getByText("Project, 7 days left", { exact: true }).waitFor();
    await button(page.locator(".deleted li"), "Restore").click();
    await page.locator(".side .project-row").getByText("Garden").waitFor();
    assert.deepEqual(w.problems, []);
  });
});

it("the details for a report are shown before they are copied", async (t) => {
  const { page, problems } = await world(t, {
    model: "echo",
    chats: [2, 2, 2],
    page: { permissions: ["clipboard-read", "clipboard-write"] },
  });
  await page.locator(".side .chat").nth(2).waitFor();
  const names = (await page.locator(".side .chat .open").allInnerTexts()).map((one) => one.trim());
  await page.evaluate(() => (location.hash = "#/settings/about"));
  await button(page, "Show details").click();
  const sheet = page.getByRole("dialog");
  const text = await sheet.locator("pre").innerText();
  assert.match(text, /^L-Ai \d+\.\d+\.\d+, /);
  assert.match(text, /Chats: 3, with 6 messages/);
  assert.match(text, /Page: Mozilla/);
  assert.ok(names.filter(Boolean).length > 1);
  for (const name of names.filter(Boolean)) assert.ok(!text.includes(name), "no name of a chat");
  await button(sheet, "Copy").click();
  await sheet.getByText("Copied").waitFor();
  assert.equal(await page.evaluate(() => navigator.clipboard.readText()), text);
  assert.deepEqual(problems, []);
});
