// Chats from other assistants, brought here from the file that those give out.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { chatgpt } from "./exports.mjs";
import { world } from "./world.mjs";

const button = (where, name) => where.getByRole("button", { name, exact: true });
const file = (value, name = "conversations.json") => ({
  name,
  mimeType: "application/json",
  buffer: Buffer.from(typeof value === "string" ? value : JSON.stringify(value)),
});

describe("chats from ChatGPT", { concurrency: true }, () => {
  it("are shown before they are added, and twice adds nothing twice", async (t) => {
    const { page, problems } = await world(t, { model: "echo" });
    await page.evaluate(() => (location.hash = "#/settings/chats"));
    const section = page.locator("#chats");
    const choose = (what) => section.locator("input[type=file]").setInputFiles(what);
    const sheet = page.getByRole("dialog");
    const theirs = [
      chatgpt(
        "a",
        "How long does bread rise?",
        "Two hours, **until it has doubled**.",
        "And in the fridge?",
        "A night.",
      ),
      chatgpt("b", "What is rye?", "A grain."),
    ];

    await choose(file(theirs));
    await sheet.getByText(/^2 chats from ChatGPT, from Mar 3, 2025 to Mar 3, 2025\.$/).waitFor();
    await sheet.getByRole("button", { name: "Cancel" }).click();
    await sheet.waitFor({ state: "detached" });
    assert.equal(await page.locator(".side .chat").count(), 0, "nothing was added yet");

    await choose(file(theirs));
    await sheet.getByRole("button", { name: "Add chats" }).click();
    await section.getByText("2 chats added.").waitFor();
    await page.locator(".side .chat").getByText("How long does bread rise?").click();
    await page.locator(".reply strong").getByText("until it has doubled").waitFor();
    assert.equal(await page.locator(".bubble").count(), 2);
    // It goes on like any other chat.
    await page.getByRole("textbox", { name: "Message" }).fill("And with rye?");
    await page.keyboard.press("Enter");
    await page.locator(".reply").nth(2).waitFor();

    await page.evaluate(() => (location.hash = "#/settings/chats"));
    await choose(file(theirs));
    await sheet.getByText("2 of them are here already.").waitFor();
    await sheet.getByRole("button", { name: "Add chats" }).click();
    await section.getByText("Everything in this file is here already.").waitFor();
    assert.equal(await page.locator(".side .chat").count(), 2);
    assert.deepEqual(problems, []);
  });

  it("don't come from any other file", async (t) => {
    const { page, problems } = await world(t, { model: "echo" });
    await page.evaluate(() => (location.hash = "#/settings/chats"));
    const sheet = page.getByRole("dialog");
    for (const [what, says] of [
      [file("a shopping list", "list.zip"), "There are no chats from ChatGPT or Claude in this file."],
      [file(JSON.stringify([chatgpt("a", "Hello")]).slice(0, -9)), "This file is damaged or incomplete."],
      [file([]), "There are no chats in this file that can be added."],
    ]) {
      await page.locator("#chats input[type=file]").setInputFiles(what);
      await sheet.getByRole("alert").getByText(says).waitFor();
      await sheet.getByRole("button", { name: "Close" }).last().click();
      await sheet.waitFor({ state: "detached" });
    }
    assert.deepEqual(
      problems.filter((one) => !one.includes("400")),
      [],
    );
  });

  it("say how far they are, and can be stopped", async (t) => {
    const { page } = await world(t, { model: "echo" });
    await page.evaluate(() => (location.hash = "#/settings/chats"));
    const many = Array.from({ length: 1500 }, (_, n) =>
      chatgpt(`c${n}`, `Question ${n}`, "Yes. ".repeat(400)),
    );
    await page.locator("#chats input[type=file]").setInputFiles(file(many));
    await page.getByRole("dialog").getByRole("button", { name: "Add chats" }).click();
    await page.getByText(/^Adding chats: [1-9][\d,]* of 1,500$/).waitFor(); // some are in
    await button(page.locator("#chats"), "Stop").click();
    await page.getByText("You stopped it. Choose the same file again to add the rest.").waitFor();
    await button(page.locator("#chats"), "Choose file").waitFor();
    await page.locator(".side .chat").first().waitFor();
  });
});
