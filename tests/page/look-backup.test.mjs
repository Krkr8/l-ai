// Backups in every style, light and dark: the settings, what is in a file, the end, a broken file and damaged data.
import { readdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chatgpt } from "./exports.mjs";
import { everyLook } from "./looks.mjs";

everyLook("backups", { model: "echo", chats: [4, 6] }, async (w, { mode, look }) => {
  const { page, engine } = w;
  const to = (hash) => page.evaluate((value) => (location.hash = value), hash);
  const write = (text) =>
    page.evaluate(async (text) => {
      const { base } = await (await fetch("/api/main")).json();
      await fetch("/api/main", { method: "PUT", body: JSON.stringify({ text, base }) });
    }, text);
  await write(`# About me\n\nI repair old radios. (${mode})\n`);
  await to("#/settings/backup");
  const section = page.locator("#backup");
  await section.getByRole("button", { name: "Make a backup now" }).click();
  await section.getByText(/^Saved as “.*”\.$/).waitFor();
  await section.evaluate((one) => one.scrollIntoView());
  await look("backup");

  const folder = join(engine.data, "Documents", "L-Ai backups");
  const newest = readdirSync(folder).sort().at(-1);
  await write(`# About me\n\nI grow tomatoes on the balcony. (${mode})\n`);
  const choose = (path) => section.locator("input[type=file]").setInputFiles(path);
  await choose(join(folder, newest));
  const sheet = page.getByRole("dialog");
  await sheet.getByText("Keep the main file you have").waitFor();
  await look("restore");
  await sheet.getByRole("button", { name: "Restore", exact: true }).click();
  await sheet.getByRole("button", { name: "Done" }).waitFor();
  await look("restored");
  await sheet.getByRole("button", { name: "Done" }).click();
  await sheet.waitFor({ state: "detached" });

  const broken = join(engine.data, "holiday photos.zip");
  writeFileSync(broken, "not a backup at all");
  await choose(broken);
  await sheet.getByRole("alert").waitFor();
  await look("no-backup");
  await page.keyboard.press("Escape");
  await sheet.waitFor({ state: "detached" });

  await to("#/settings/chats");
  const theirs = join(engine.data, `conversations ${mode}.json`);
  writeFileSync(theirs, JSON.stringify([chatgpt(mode, "How long does bread rise?"), { mapping: {} }]));
  await page.locator("#chats input[type=file]").setInputFiles(theirs);
  await sheet.getByRole("button", { name: "Add chats" }).waitFor();
  await look("import");
  await sheet.getByRole("button", { name: "Add chats" }).click();
  await page.getByText("1 chat added.").waitFor();
  await page.locator("#chats").evaluate((one) => one.scrollIntoView({ block: "end" }));
  await look("imported");

  // What the engine says after it had to put the data aside.
  await page.route("**/api/state", async (route) => {
    const answer = await route.fetch();
    const kept = "/home/kim/.local/share/l-ai/damaged/l-ai 2026-12-20 09.41.12.db";
    await route.fulfill({ response: answer, json: { ...(await answer.json()), damaged: { at: 1, kept } } });
  });
  await page.reload();
  await sheet.getByText("/damaged/", { exact: false }).waitFor();
  await look("damaged");
  await page.unroute("**/api/state");
  await page.reload();
  await section.waitFor();
});
