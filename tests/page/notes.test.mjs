// The main file, projects, attached files and search, used like a person does.
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { describe, it } from "node:test";
import { choose, root, shots, until, world } from "./world.mjs";

const PNG = readFileSync(join(root, "desktop/icons/icon.png"));
const main = (w) => join(w.engine.data, "main.md");
const paper = (page) => page.getByRole("textbox", { name: "Main file" });
const openMain = (page) => page.getByRole("button", { name: "Main file", exact: true }).click();
const asked = async (w) => JSON.stringify((await w.log()).at(-1));

describe("the main file", { concurrency: process.env.CI ? 2 : 4 }, () => {
  it("is written on its page, saved by itself, and goes along with every chat", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await openMain(page);
    await paper(page).press("Control+End");
    await page.keyboard.type("- I water the ferns on Tuesdays");
    await page.getByText("Saved", { exact: true }).waitFor();
    assert.match(readFileSync(main(w), "utf8"), /ferns on Tuesdays/);
    await page.screenshot({ path: `${shots}/m4-main.png` });
    await page
      .getByRole("button", { name: /New chat/ })
      .first()
      .click();
    await w.say("Hello");
    await w.finished();
    assert.match(await asked(w), /ferns on Tuesdays/);
    assert.deepEqual(w.problems, []);
  });

  it("takes over what another program writes, and never loses what is written here", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await openMain(page);
    writeFileSync(main(w), "# About me\n\nFrom another program\n");
    await until(
      async () => (await paper(page).inputValue()).includes("From another program"),
      "the new text",
    );
    // Both change at the same time: what is written here can't be saved until the other one is there.
    let go;
    const held = new Promise((done) => (go = done));
    await page.route("**/api/main", async (route) => {
      if (route.request().method() === "PUT") await held;
      await route.continue();
    });
    await paper(page).press("Control+End");
    await page.keyboard.type("Written here");
    writeFileSync(main(w), "# About me\n\nOnly in the other program\n");
    await new Promise((done) => setTimeout(done, 1800));
    assert.match(await paper(page).inputValue(), /Written here/);
    go();
    await page.getByText("This file was also changed somewhere else").waitFor();
    await page.screenshot({ path: `${shots}/m4-conflict.png` });
    await page.keyboard.type(", and on and on");
    assert.match(await paper(page).inputValue(), /Written here, and on and on/, "typing goes on");
    await page.getByRole("button", { name: "The other one" }).click();
    await until(async () => /Only in the other/.test(await paper(page).inputValue()), "the other text");
    await page.getByRole("button", { name: "Earlier versions" }).click();
    await page.getByText("Not used, because it was changed").click();
    await page.getByText("Lines that aren't in the file now are marked.").waitFor();
    await page.locator(".version-text").getByText("Written here, and on and on").waitFor();
    await page.screenshot({ path: `${shots}/m4-version.png` });
    await page.getByRole("button", { name: "Go back to this version" }).click();
    await until(() => /Written here/.test(readFileSync(main(w), "utf8")), "the old version in the file");
    await until(
      async () => /Written here/.test(await paper(page).inputValue()),
      "the old version on the page",
    );
    // The other answer to the same question.
    await paper(page).press("Control+End");
    let more;
    const again = new Promise((done) => (more = done));
    await page.unroute("**/api/main");
    await page.route("**/api/main", async (route) => {
      if (route.request().method() === "PUT") await again;
      await route.continue();
    });
    await page.keyboard.type(" and more");
    writeFileSync(main(w), "Somebody else again\n");
    await new Promise((done) => setTimeout(done, 1500));
    more();
    await page.getByRole("button", { name: "What I wrote here" }).click();
    await until(() => /and more/.test(readFileSync(main(w), "utf8")), "my text in the file");
    assert.deepEqual(w.problems, []);
  });

  it("only gets a suggested line after a yes", async (t) => {
    const w = await world(t, { model: "suggests" });
    const { page } = w;
    const before = readFileSync(main(w), "utf8");
    await w.say("I moved to the coast");
    const card = page.getByRole("region", { name: "Suggestion for your main file" });
    await card.waitFor();
    await w.finished();
    assert.equal(readFileSync(main(w), "utf8"), before, "nothing is added before the yes");
    const line = await card.locator("blockquote").innerText();
    await page.screenshot({ path: `${shots}/m4-suggestion.png` });
    await card.getByRole("button", { name: "Add" }).click();
    await card.getByText("Added to your main file").waitFor();
    assert.ok(readFileSync(main(w), "utf8").includes(line));
    await page.getByRole("button", { name: "Undo" }).click();
    await until(() => readFileSync(main(w), "utf8") === before, "the file as it was");
    await w.say("I moved to the coast again");
    const second = card.nth(1);
    await second.waitFor();
    await page.waitForTimeout(700); // a click right after the last one is taken for a double click
    await second.getByRole("button", { name: "No", exact: true }).click();
    await second.getByText("Not added").waitFor();
    assert.equal(readFileSync(main(w), "utf8"), before);
    assert.deepEqual(w.problems, []);
  });

  it("takes something from a message, at a chosen place", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await w.say("Ferns like it moist");
    await w.finished();
    await page.locator(".reply").getByRole("button", { name: "Add to main file" }).click();
    const sheet = page.getByRole("dialog");
    await sheet.getByLabel("Text").fill("My ferns like it moist");
    await choose(page, sheet.getByLabel("Where"), "Under “What I like”");
    await page.screenshot({ path: `${shots}/m4-add.png` });
    await sheet.getByRole("button", { name: "Add", exact: true }).click();
    await page.getByText("Added to the main file").waitFor();
    assert.match(readFileSync(main(w), "utf8"), /## What I like\n\n- My ferns like it moist\n/);
    assert.deepEqual(w.problems, []);
  });
});

describe("projects", { concurrency: process.env.CI ? 2 : 4 }, () => {
  it("keep chats together, with their own instructions", async (t) => {
    const w = await world(t, { model: "echo", chats: [4, 2, 2] });
    const { page } = w;
    const side = page.getByRole("navigation");
    await side.getByRole("button", { name: "New project" }).click();
    await page.getByLabel("Name of the project").fill("Balcony garden");
    await page.keyboard.press("Enter");
    await page.getByRole("heading", { name: "Balcony garden" }).waitFor();
    await page.getByLabel("Instructions").fill("Answer for a balcony without much sun.");
    await page.getByText("Saved", { exact: true }).waitFor();
    await w.say("What should I plant?");
    await w.finished();
    assert.match(await asked(w), /without much sun/);
    await side
      .getByRole("button", { name: "Plants for a shady balcony", exact: true })
      .click({ button: "right" });
    await page.getByRole("menuitem", { name: "Move to project" }).click();
    await page.getByRole("menuitem", { name: "Balcony garden" }).waitFor();
    await page.screenshot({ path: `${shots}/m4-move.png` });
    await page.getByRole("menuitem", { name: "Balcony garden" }).click();
    await side.locator(".inside").getByText("Plants for a shady balcony").waitFor();
    await side.getByRole("button", { name: "Balcony garden", exact: true }).click();
    await page.locator(".project .rows").getByText("Plants for a shady balcony").waitFor();
    await page.screenshot({ path: `${shots}/m4-project.png` });
    await side.getByText("Balcony garden").click({ button: "right" });
    await page.getByRole("menuitem", { name: "Delete" }).click();
    await page.getByText("Project deleted. Its chats are still there.").waitFor();
    await side.getByRole("button", { name: "Plants for a shady balcony", exact: true }).waitFor();
    assert.equal(await side.locator(".inside").count(), 0);
    await page.getByRole("button", { name: "Undo" }).click();
    await side.locator(".inside").getByText("Plants for a shady balcony").waitFor();
    assert.deepEqual(w.problems, []);
  });
});

describe("the files of a project", { concurrency: process.env.CI ? 2 : 4 }, () => {
  const text = (name, words) => ({ name, mimeType: "text/plain", buffer: Buffer.from(words) });
  const garden = async (w) => {
    await w.page.evaluate(async () => {
      const made = await fetch("/api/projects", { method: "POST", body: JSON.stringify({ name: "Garden" }) });
      location.hash = `#/project/${(await made.json()).project.id}`;
    });
    return w.page.getByRole("region", { name: "Files" });
  };

  it("go along with every chat in it, and can be taken out and back", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    const files = await garden(w);
    await files.getByText("Every chat in this project can use them.").waitFor();
    await files
      .locator("input[type=file]")
      .setInputFiles([
        text("plan.txt", "The tomatoes stand on the left"),
        text("seeds.txt", "Basil and mint"),
        { name: "balcony.png", mimeType: "image/png", buffer: PNG },
      ]);
    await files.getByText("There is no text in this file").waitFor();
    await files.getByRole("button", { name: "Remove balcony.png" }).click();
    await until(async () => (await files.getByRole("listitem").count()) === 2, "two files");
    await page.screenshot({ path: `${shots}/m4-project-files.png` });
    await files.getByRole("button", { name: "Remove seeds.txt" }).click();
    await page.getByText("seeds.txt was removed from this project").waitFor();
    await until(async () => (await files.getByRole("listitem").count()) === 1, "one file");
    await w.say("Where are the tomatoes?");
    await w.finished();
    assert.match(await asked(w), /stand on the left/);
    assert.doesNotMatch(await asked(w), /Basil and mint/);
    await page.goBack();
    await files.getByRole("button", { name: "Remove plan.txt" }).click();
    await page.getByRole("button", { name: "Undo" }).click();
    await files.getByRole("button", { name: "Remove plan.txt" }).waitFor();
    await page.reload();
    await files.getByText("plan.txt").waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("can be dropped there, while the rest of the page is for the message", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    const files = await garden(w);
    await files.waitFor();
    let answers = () => {}; // the news that the project has the file often comes before the answer
    const held = new Promise((done) => {
      answers = done;
    });
    await page.route("**/api/projects/*/files", async (route) => {
      const answer = await route.fetch();
      await held;
      await route.fulfill({ response: answer });
    });
    const give = (event, to, name) =>
      page.evaluate(
        ([event, to, name]) => {
          const dataTransfer = new DataTransfer();
          dataTransfer.items.add(new File(["Some words"], name, { type: "text/plain" }));
          document
            .querySelector(to)
            .dispatchEvent(new DragEvent(event, { bubbles: true, cancelable: true, dataTransfer }));
        },
        [event, to, name],
      );
    await give("dragover", ".project-files", "for all.txt");
    await page.locator(".project-files[data-dropping]").waitFor();
    assert.equal(await page.locator(".box[data-dropping]").count(), 0);
    await give("drop", ".project-files", "for all.txt");
    await files.locator(".chip:not([data-busy])").first().waitFor();
    assert.equal(await files.getByRole("listitem").count(), 1, "shown once");
    answers();
    await give("drop", ".project h1", "for one.txt");
    await page.locator(".box .chip").getByText("for one.txt").waitFor();
    assert.equal(await files.getByRole("listitem").count(), 1);
    assert.deepEqual(w.problems, []);
  });
});

describe("attached files", { concurrency: process.env.CI ? 2 : 4 }, () => {
  it("come by button, drop and paste", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await page.locator("input[type=file]").setInputFiles([
      {
        name: "watering plan.md",
        mimeType: "text/markdown",
        buffer: Buffer.from("# Plan\n\nEvery second day"),
      },
      { name: "broken.bin", mimeType: "application/octet-stream", buffer: Buffer.from([0, 1, 2, 0, 0, 7]) },
    ]);
    await page.getByText("This kind of file can't be read").waitFor();
    const give = (event, type, name, bytes) =>
      page.evaluate(
        ([event, type, name, bytes]) => {
          const data = new DataTransfer();
          data.items.add(new File([new Uint8Array(bytes)], name, { type }));
          const to = document.querySelector(".box textarea");
          const init = { bubbles: true, cancelable: true };
          to.dispatchEvent(
            event === "paste"
              ? new ClipboardEvent("paste", { ...init, clipboardData: data })
              : new DragEvent(event, { ...init, dataTransfer: data }),
          );
        },
        [event, type, name, [...bytes]],
      );
    await give("dragover", "image/png", "balcony.png", PNG);
    await page.locator(".box[data-dropping]").waitFor();
    await give("drop", "image/png", "balcony.png", PNG);
    await page.locator(".chip img").waitFor();
    await give("paste", "text/plain", "pasted.txt", Buffer.from("Pasted words"));
    // Copied in a file manager, but the system hands over only the places.
    // WebKit names the kind and keeps even the places to itself. A copied link is only a text.
    const copied = (places) =>
      page.getByLabel("Message", { exact: true }).evaluate((box, text) => {
        const clipboardData = new DataTransfer();
        clipboardData.setData("text/uri-list", text);
        const paste = new ClipboardEvent("paste", { clipboardData, bubbles: true, cancelable: true });
        box.dispatchEvent(paste);
        return paste.defaultPrevented;
      }, places);
    assert.equal(await copied("https://example.org/roses"), false);
    assert.equal(await copied(""), true);
    assert.equal(await copied("file:///home/ada/list.txt\r\nfile:///home/ada/pot.png"), true);
    await page.getByText("These files can't be pasted").waitFor();
    await page.getByText("pasted.txt").waitFor();
    await page.getByLabel("Message", { exact: true }).fill("What do you think?");
    await page.screenshot({ path: `${shots}/m4-chips.png` });
    await page.keyboard.press("Enter");
    await page.getByText("Not every file can be used").waitFor();
    await page.getByRole("button", { name: "Remove broken.bin" }).click();
    await page.getByText("Not every file can be used").waitFor({ state: "detached" });
    await page.keyboard.press("Enter");
    await page
      .getByRole("button", { name: "Send", exact: true })
      .click()
      .catch(() => {});
    await w.finished();
    const body = await asked(w);
    assert.match(body, /Every second day/);
    assert.match(body, /Pasted words/);
    assert.match(body, /image/);
    await page.screenshot({ path: `${shots}/m4-sent.png` });
    await page.getByRole("button", { name: "Show balcony.png" }).click();
    await page.getByRole("dialog").locator("img").waitFor();
    await page.keyboard.press("Escape");
    assert.equal(await page.locator(".chips").count(), 0);
    // While one edits the message, its files stay in sight: they are sent again.
    await page.getByRole("button", { name: "Edit" }).click();
    await page.locator(".said.editing").getByRole("button", { name: "Show balcony.png" }).waitFor();
    await page.locator(".said.editing").getByText("watering plan.md").waitFor();
    await page.keyboard.press("Escape");
    assert.deepEqual(w.problems, []);
  });

  it("take a pasted picture from an older WebKit too", async (t) => {
    const w = await world(t, { model: "echo" });
    await w.page.locator("textarea").evaluate(
      (to, bytes) => {
        const item = new ClipboardItem({
          "image/png": new Blob([new Uint8Array(bytes)], { type: "image/png" }),
        });
        Object.defineProperty(navigator, "clipboard", { value: { read: async () => [item] } });
        const nothing = new ClipboardEvent("paste", { bubbles: true, clipboardData: new DataTransfer() });
        to.dispatchEvent(nothing);
      },
      [...PNG],
    );
    await w.page.locator(".chip img").waitFor();
    assert.deepEqual(w.problems, []);
  });
});

describe("search", { concurrency: process.env.CI ? 2 : 4 }, () => {
  it("finds words in files, and goes to the message or the project they belong to", async (t) => {
    const w = await world(t, { model: "echo", chats: [2] });
    const { page } = w;
    const text = (name, words) => ({ name, mimeType: "text/plain", buffer: Buffer.from(words) });
    await page
      .locator("input[type=file]")
      .setInputFiles(text("diary.txt", "The Kéeper hid a silver compass"));
    await w.say("Read this, please");
    await w.finished();
    await page.evaluate(async () => {
      const made = await fetch("/api/projects", { method: "POST", body: JSON.stringify({ name: "Garden" }) });
      location.hash = `#/project/${(await made.json()).project.id}`;
    });
    await page.locator(".project-files input").setInputFiles(text("prices.csv", "hosta,7.90"));
    await page.locator(".project-files .chip:not([data-busy])").waitFor();
    const find = async (words) => {
      await page.keyboard.press("Control+k");
      await page.getByRole("combobox", { name: "Search everything" }).fill(words);
    };
    await find("silver keeper");
    const row = page.getByRole("option").filter({ hasText: "diary.txt" });
    await row.waitFor();
    assert.deepEqual(await row.locator("mark").allTextContents(), ["Kéeper", "silver"]);
    await page.getByText("In files", { exact: true }).waitFor();
    await page.screenshot({ path: `${shots}/m4-search-files.png` });
    await page.keyboard.press("Enter");
    await page.locator(".said").filter({ hasText: "Read this, please" }).waitFor();
    await find("hosta");
    await page.getByRole("option").filter({ hasText: "prices.csv" }).click();
    await page.getByRole("heading", { name: "Garden" }).waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("finds words in chats, goes to the place and marks them", async (t) => {
    const w = await world(t, { model: "echo", chats: [120, 4, 4] });
    const { page } = w;
    const find = async (text) => {
      if (!(await page.getByRole("dialog").count())) await page.keyboard.press("Control+k");
      await page.getByRole("combobox", { name: "Search everything" }).fill(text);
    };
    await find("shady 6");
    const row = page.getByRole("option", { name: /shady/ }).filter({ hasText: "(6" });
    await row.first().waitFor();
    await page.screenshot({ path: `${shots}/m4-search.png` });
    await find("tides 2");
    await page.getByRole("option").filter({ hasText: "tides" }).last().waitFor();
    await page.getByRole("option").filter({ hasText: "(2)" }).first().click();
    await page.locator(".said").filter({ hasText: "(2)" }).first().waitFor();
    await until(() => page.evaluate(() => (CSS.highlights?.get("found")?.size ?? 1) > 0), "the marks");
    await page.screenshot({ path: `${shots}/m4-found.png` });
    await find("الطبخ");
    await page.getByRole("option").filter({ hasText: "الطبخ" }).first().waitFor();
    await page.screenshot({ path: `${shots}/m4-search-arabic.png` });
    await find("nothing like this");
    await page.getByText("Nothing matches “nothing like this”.").waitFor();
    assert.deepEqual(w.problems, []);
  });
});
