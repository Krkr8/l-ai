// The main file, projects, files and search in every style, light and dark, at a desk and on a phone.
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { everyLook } from "./looks.mjs";
import { root } from "./world.mjs";

const ABOUT = `# About me

I rent a flat with a small balcony that faces north.

## What I like

- Short answers with one clear suggestion
- أحب القهوة بدون سكر

## What I'm working on

- A balcony that stays green in winter
`;
const picture = readFileSync(join(root, "desktop/icons/icon.png"));

everyLook("notes", { model: "suggests", chats: [4, 2, 6] }, async (w, { small, mode, look }) => {
  const { page } = w;
  const side = page.getByRole("navigation");
  const menu = () => small && page.getByRole("button", { name: "Show chats" }).click();
  const to = (hash) => page.evaluate((value) => (location.hash = value), hash);
  if (mode === "light") {
    writeFileSync(join(w.engine.data, "main.md"), ABOUT);
    await menu();
    await side.getByRole("button", { name: "New project" }).click();
    await page.getByLabel("Name of the project").fill("Balcony garden");
    await look("project-new");
    await page.keyboard.press("Enter");
    await page.getByLabel("Instructions").fill("Answer for a balcony without much sun.\nPrices in euros.");
    await page.getByText("Saved", { exact: true }).waitFor();
    const files = page.getByRole("region", { name: "Files" });
    await files.locator("input[type=file]").setInputFiles([
      { name: "What grows in the shade.txt", mimeType: "text/plain", buffer: Buffer.from("Ferns and ivy") },
      { name: "prices.csv", mimeType: "text/csv", buffer: Buffer.from("fern,4.50\nivy,3.20") },
    ]);
    await files.locator(".chip:not([data-busy])").nth(1).waitFor();
  } else {
    await menu();
    await side.getByRole("button", { name: "Balcony garden", exact: true }).click();
  }
  await page.locator(".box input[type=file]").setInputFiles([
    { name: "watering plan.md", mimeType: "text/markdown", buffer: Buffer.from("Every second day") },
    { name: "balcony.png", mimeType: "image/png", buffer: picture },
  ]);
  await page.locator(".chip img").waitFor();
  await page.getByLabel("Message", { exact: true }).fill("My balcony faces north");
  await look("project");
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await page.getByRole("region", { name: "Suggestion for your main file" }).waitFor();
  await w.finished();
  await look("suggestion");
  await page.locator(".reply").getByRole("button", { name: "Add to main file" }).click();
  await look("note");
  await page.keyboard.press("Escape");
  await page.getByRole("dialog").waitFor({ state: "detached" });
  if (small) {
    await menu();
    await look("projects");
    await page.keyboard.press("Escape");
  }
  await to("#/main");
  await page.getByText("What you write here").waitFor();
  await look("main");
  await page.getByRole("button", { name: "Earlier versions" }).click();
  await page.getByText("The first outline").waitFor();
  await look("versions");
  await page.getByText("The first outline").click();
  await page.getByText("Lines that aren't in the file now are marked.").waitFor();
  await look("version");
  await page.keyboard.press("Escape");
  await page.getByRole("dialog").waitFor({ state: "detached" });
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox").fill("balcony");
  await page.getByRole("option").nth(5).waitFor();
  await look("find");
  await page.keyboard.press("Escape");
  await page.getByRole("dialog").waitFor({ state: "detached" });
  await to("#/");
  await page.getByText("What would you like to talk about?").waitFor();
});
