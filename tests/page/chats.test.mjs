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
