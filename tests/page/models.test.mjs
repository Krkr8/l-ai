// Models the way a person meets them: the first start, other programs and clouds, choosing, and pausing.
import assert from "node:assert/strict";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { describe, it } from "node:test";
import { shots, until, world } from "./world.mjs";

const settings = (w) => w.page.evaluate(async () => (await (await fetch("/api/state")).json()).settings);
const picker = (w) => w.page.getByRole("button", { name: /^Model: / });

async function add(w, kind) {
  await w.page.evaluate(() => (location.hash = "#/settings/models"));
  await w.page.getByRole("button", { name: "Add a model" }).click();
  await w.page
    .getByRole("dialog")
    .getByRole("button", { name: new RegExp(`^${kind}`) })
    .click();
}
const closed = (w) => w.page.getByRole("dialog").waitFor({ state: "detached" });

/** A model file with nothing in it but what it is. */
function gguf(path, name) {
  const text = (value) => {
    const size = Buffer.alloc(8);
    size.writeBigUInt64LE(BigInt(value.length));
    return Buffer.concat([size, Buffer.from(value)]);
  };
  const number = (value) => Buffer.from(new Uint32Array([value]).buffer);
  const head = Buffer.alloc(24);
  head.write("GGUF");
  head.writeUInt32LE(3, 4);
  head.writeBigUInt64LE(2n, 16);
  const facts = [
    text("general.architecture"),
    number(8),
    text("tiny"),
    text("general.name"),
    number(8),
    text(name),
  ];
  writeFileSync(path, Buffer.concat([head, ...facts]));
}

describe("models", { concurrency: process.env.CI ? 2 : 6 }, () => {
  it("the first start leads to a model, with the keyboard alone", async (t) => {
    const w = await world(t, { fresh: true });
    const { page } = w;
    await page.keyboard.type("Robin");
    await page.keyboard.press("Enter");
    await page.getByRole("heading", { name: "Choose a look" }).waitFor();
    await page.getByRole("radio", { name: /Emerald/ }).press("Space");
    await page.locator("html[data-style=emerald]").waitFor();
    await page.getByRole("button", { name: "Continue" }).press("Enter");
    // Weekly backups are offered once, and stay off until somebody wants them.
    await page.getByRole("heading", { name: "Keep your chats safe" }).waitFor();
    await page.getByText("L-Ai backups").waitFor();
    assert.equal((await settings(w)).weekly_backups, false);
    await page.keyboard.press("Enter");
    await page.getByRole("heading", { name: "Give Robin a model" }).waitFor();
    assert.equal((await settings(w)).weekly_backups, true);
    await page.getByRole("button", { name: "Download" }).press("Enter");

    const bar = page.getByRole("progressbar");
    await until(async () => Number(await bar.getAttribute("aria-valuenow")) > 0, "progress");
    await page.getByRole("button", { name: "Pause" }).click();
    await page.getByText(/^Paused at/).waitFor();
    await w.engine.end("SIGKILL");
    await w.engine.start();
    await page.getByText(/^Paused at/).waitFor();
    await page.getByRole("button", { name: "Go on" }).click();
    await page.getByText(/left$/).waitFor();
    await page.getByRole("button", { name: "Look around while it downloads" }).click();
    await page.getByPlaceholder("Write to Robin").waitFor();
    await page.getByRole("button", { name: /^Downloading/ }).click();
    await page.getByRole("button", { name: "Cancel" }).click();
    await page.getByText("No models yet.").waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("the first start ends with Enter when a model is there already", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page, problems } = w;
    await page.evaluate(() =>
      fetch("/api/settings", {
        method: "PATCH",
        body: '{"welcomed":false}',
        headers: { "Content-Type": "application/json" },
      }),
    );
    await page.getByRole("button", { name: "Continue" }).waitFor();
    await page.keyboard.press("Enter");
    await page.getByRole("heading", { name: "Choose a look" }).waitFor();
    await page.getByRole("button", { name: "Continue" }).press("Enter");
    await page.getByRole("button", { name: "Decide later" }).press("Enter");
    await page.getByRole("button", { name: "Start" }).waitFor();
    await page.keyboard.press("Enter");
    await page.getByPlaceholder("Write to").waitFor();
    assert.equal((await settings(w)).weekly_backups, false);
    assert.deepEqual(problems, []);
  });

  it("a model to download has its name above what is said about it", async (t) => {
    const phone = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true };
    const w = await world(t, { model: "echo", page: phone });
    const { page } = w;
    await page.evaluate(() => (location.hash = "#/settings/models"));
    await page.getByRole("button", { name: "Add a model" }).click();
    const card = page.getByRole("dialog").locator(".offer").first();
    await card.getByRole("button", { name: "Download" }).waitFor();
    // All at once: the window is still on its way up, so one after the other they wouldn't be of the same moment.
    const [name, said, all] = await card.evaluate((one) =>
      [one.querySelector("strong"), one.querySelector("p"), one].map((part) =>
        part.getBoundingClientRect().toJSON(),
      ),
    );
    assert.ok(name.bottom <= said.top + 0.5, `${name.bottom} is below ${said.top}`);
    assert.ok(said.width > all.width * 0.8, `${said.width} of ${all.width}`);
    assert.deepEqual(w.problems, []);
  });

  it("a cloud says what is wrong with a key, and is always marked", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await add(w, "Anthropic");
    const dialog = page.getByRole("dialog");
    for (const [key, said] of [
      ["wrong", "Anthropic didn't accept this key"],
      ["empty", "there is no credit on this account"],
    ]) {
      await dialog.getByLabel("Key", { exact: true }).fill(key);
      await dialog.getByRole("button", { name: "Connect" }).click();
      await dialog.getByRole("alert").filter({ hasText: said }).waitFor();
    }
    await dialog.getByLabel("Key", { exact: true }).fill("good");
    await dialog.getByRole("button", { name: "Connect" }).click();
    await closed(w);
    assert.equal((await settings(w)).model, "test/echo", "nothing goes to a cloud without being chosen");

    await page.evaluate(() => (location.hash = "#/"));
    await picker(w).click();
    await page.getByLabel("Search models").fill("claude echo");
    await page.keyboard.press("Enter");
    await page.getByText("To answer, Anthropic receives everything in this chat").waitFor();
    await page.getByRole("button", { name: "Model: Claude echo, leaves this computer" }).waitFor();
    await w.say("Hello");
    await w.finished();
    assert.match(await w.reply().innerText(), /You said: Hello/);
    assert.equal(await page.getByText("To answer, Anthropic receives").count(), 0, "it is said once");
    await page.getByText("This chat is sent to Anthropic").waitFor();
    assert.match((await w.log()).at(-1).key, /good/);
    assert.ok(!(await page.content()).includes('"good"'));
    assert.deepEqual(w.problems, []);
  });

  it("LM Studio asks for a key only when it wants one", async (t) => {
    const w = await world(t, { model: "slow" });
    const dialog = w.page.getByRole("dialog");
    await w.lock("sk-lm-invented");
    await add(w, "LM Studio");
    await dialog.getByText("LM Studio is set to answer only with a key").waitFor();
    assert.equal(await dialog.getByRole("alert").count(), 0, "nobody has typed a wrong one yet");
    await w.page.screenshot({ path: `${shots}/lmstudio-key.png` });
    await dialog.getByRole("button", { name: "Connect" }).click();
    await dialog.getByRole("alert").filter({ hasText: "Enter the key first" }).waitFor();
    await dialog.getByLabel("Key", { exact: true }).fill("sk-lm-other");
    await dialog.getByRole("button", { name: "Connect" }).click();
    await dialog.getByRole("alert").filter({ hasText: "LM Studio didn't accept this key" }).waitFor();
    await dialog.getByLabel("Key", { exact: true }).fill("sk-lm-invented");
    await dialog.getByRole("button", { name: "Connect" }).click();
    await closed(w);
    assert.deepEqual(w.problems, []);
  });

  for (const [name, needsKey] of [
    ["OpenAI", true],
    ["Anthropic", true],
    ["Google", true],
    ["OpenRouter", true],
    ["DeepSeek", true],
    ["LM Studio", false],
    ["Ollama", false],
  ])
    it(`${name}: answers, and every error says what to do`, { timeout: 60_000 }, async (t) => {
      const w = await world(t, { model: "slow", settings: { cloud_known: true } });
      const { page } = w;
      const dialog = page.getByRole("dialog");
      const refused = (words) => dialog.getByRole("alert").filter({ hasText: words }).waitFor();
      await add(w, name);
      if (needsKey) {
        const connect = async (key) => {
          await dialog.getByLabel("Key", { exact: true }).fill(key);
          await dialog.getByRole("button", { name: "Connect" }).click();
        };
        await connect("wrong");
        await refused(`${name} didn't accept this key`);
        await connect("empty");
        await refused("there is no credit on this account");
        await connect("good");
      }
      if (name === "OpenRouter") {
        await dialog.getByRole("checkbox").first().check();
        await dialog.getByRole("button", { name: "Show 1 model" }).click();
      }
      await closed(w);
      await page.evaluate(() => (location.hash = "#/"));
      await picker(w).click();
      await page.getByLabel("Search models").fill(`${name === "Anthropic" ? "claude" : ""} echo`);
      await page.getByRole("option").filter({ hasText: /echo/i }).last().click();
      for (const [text, words] of [
        ["hello", /You said: hello/],
        ["wrong-key", /didn't accept the key.*Models and keys/s],
        ...(needsKey ? [["no-credit", /no credit left/]] : []),
        ["rate-limit", /Too many requests for now/],
        ["overloaded", /overloaded right now/],
        ["cut-off", /connection broke/],
      ]) {
        await w.say(text);
        await w
          .reply()
          .getByText(words)
          .or(w.reply().filter({ hasText: words }))
          .first()
          .waitFor();
        await w.finished();
        if (needsKey) await page.getByText(`This chat is sent to ${name}`).waitFor();
      }
      await w.endModels();
      await w.say("hello again");
      const gone = needsKey ? /can't be reached. Check the internet/ : /Check that it is running/;
      await w.reply().filter({ hasText: gone }).waitFor();
      await page.screenshot({ path: `${shots}/gone-${name}.png` });
      assert.deepEqual(w.problems, []);
    });

  it("from a long list only the wanted ones are shown", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await add(w, "OpenRouter");
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Key", { exact: true }).fill("good");
    await dialog.getByRole("button", { name: "Connect" }).click();
    await dialog.getByLabel("Search models").fill("maker 3 model 31");
    await dialog.getByRole("checkbox").check();
    await dialog.getByRole("button", { name: "Show 1 model" }).click();
    await closed(w);
    await page.evaluate(() => (location.hash = "#/"));
    await picker(w).click();
    await page.getByLabel("Search models").fill("maker");
    assert.equal(await page.getByRole("option").count(), 1);
  });

  it("Ollama is found, and a chat keeps its model", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await add(w, "Ollama");
    await closed(w);
    await page.evaluate(() => (location.hash = "#/"));
    await w.say("First");
    await w.finished();
    const signed = () => page.locator(".signature").allTextContents();
    assert.deepEqual(await signed(), [], "there is only one model");
    await picker(w).click();
    await page.getByLabel("Search models").fill("ollama thinking");
    const soon = page.waitForRequest((one) => one.url().endsWith("/api/soon"));
    await page.getByRole("option").click();
    assert.match((await soon).postDataJSON().model, /thinking/, "it gets ready while somebody writes");
    await page.getByRole("button", { name: "Model: thinking" }).click();
    await page.getByRole("switch", { name: /Think longer/ }).click();
    await page.keyboard.press("Escape");
    await w.say("Second");
    await w.finished();
    await w.reply().getByRole("button", { name: "Thought about it" }).waitFor();
    assert.deepEqual(await signed(), ["echo", "thinking"], "now it matters who wrote what");
    await page.getByRole("button", { name: "New chat" }).first().click();
    await page.getByRole("button", { name: "Model: echo" }).waitFor();
    await page.getByRole("button", { name: "First", exact: true }).click();
    await page.getByRole("button", { name: "Model: thinking" }).waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("a cloud shows its thoughts, and can be told to answer sooner", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await add(w, "Google");
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Key", { exact: true }).fill("good");
    await dialog.getByRole("button", { name: "Connect" }).click();
    await closed(w);
    await page.evaluate(() => (location.hash = "#/"));
    await picker(w).click();
    await page.getByLabel("Search models").fill("gemini echo");
    await page.getByRole("option").click();
    await picker(w).click();
    assert.equal(await page.getByRole("switch", { name: /Think longer/ }).count(), 0, "this one can't");
    await page.getByLabel("Search models").fill("gemini thinking");
    await page.getByRole("option").click();
    await w.say("What is six times seven?");
    await w.finished();
    await w.reply().getByRole("button", { name: "Thought about it" }).click();
    await w.reply().getByText("Six times seven is 42.").waitFor();
    await page.screenshot({ path: `${shots}/cloud-thinks.png` });
    await picker(w).click();
    const longer = page.getByRole("switch", { name: /Think longer/ });
    assert.equal(await longer.getAttribute("aria-checked"), "true", "a cloud does it unless told otherwise");
    await longer.click();
    await page.keyboard.press("Escape");
    await w.say("And now?");
    await until(async () => (await page.locator(".reply").count()) === 2, "the second reply");
    await w.finished();
    assert.equal(await w.reply().getByRole("button", { name: "Thought about it" }).count(), 0);
    assert.equal((await w.log()).at(-1).body.reasoning_effort, "low");
    assert.deepEqual(w.problems, []);
  });

  it("a reply says what it took", async (t) => {
    const w = await world(t, { model: "slow" });
    const { page } = w;
    await w.say("Hello");
    await w.finished();
    await w.reply().getByRole("button", { name: "Details" }).click();
    const details = page.getByRole("dialog", { name: "Details" });
    await details.getByText("100 tokens", { exact: true }).waitFor();
    assert.match(await details.innerText(), /Model\s+slow\s+Read\s+100 tokens\s+Written\s+20 tokens\s+Speed/);
    assert.doesNotMatch(await details.innerText(), /Cost/, "nobody said it");
    await page.screenshot({ path: `${shots}/details.png` });
    await page.keyboard.press("Escape");
    await details.waitFor({ state: "detached" });
    // From a provider that says what it cost.
    await add(w, "OpenRouter");
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Key", { exact: true }).fill("good");
    await dialog.getByRole("button", { name: "Connect" }).click();
    await dialog.getByRole("checkbox").first().check();
    await dialog.getByRole("button", { name: "Show 1 model" }).click();
    await closed(w);
    await page.evaluate(() => (location.hash = "#/"));
    await picker(w).click();
    await page.getByLabel("Search models").fill("echo");
    await page.getByRole("option").filter({ hasText: /echo/i }).last().click();
    await w.say("Hello");
    await w.finished();
    await w.reply().getByRole("button", { name: "Details" }).click();
    await details.getByText("$0.0013").waitFor();
    assert.doesNotMatch(await details.innerText(), /Speed/, "the way to a cloud says nothing about it");
    assert.deepEqual(w.problems, []);
  });

  it("pausing ends a reply at once, and resuming goes on", async (t) => {
    const w = await world(t, { model: "slow" });
    const { page } = w;
    await w.say("Hello");
    await w.reply().getByText("Here is a longer").waitFor();
    const start = Date.now();
    await page.getByRole("button", { name: "Pause AI" }).click();
    await page.getByText("AI on this computer was paused before this was finished.").waitFor();
    assert.ok(Date.now() - start < 2000);
    await page.getByRole("button", { name: "Resume and try again" }).click();
    await page.getByText("Its memory is free").waitFor({ state: "detached" });
    await page.getByText("was paused before this was finished").waitFor({ state: "detached" });
    await w.reply().getByText("Here is a longer").waitFor();
    await page.keyboard.press("Escape");
  });

  it("shows what L-Ai uses, in the colour of the look, and asks only while somebody looks", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    const GB = 2 ** 30;
    let asked = 0;
    let used = {
      memory: { used: 4 * GB, all: 15.9 * GB },
      card: { name: "Example 9000", used: 3 * GB, all: 6 * GB, load: 40 },
    };
    await page.route("**/api/usage", (route) => {
      asked += 1;
      return route.fulfill({ json: used });
    });
    await page.evaluate(() => (location.hash = "#/settings/models"));
    const bar = (name) => page.getByRole("meter", { name, exact: typeof name === "string" });
    const says = (name, text) =>
      until(async () => (await bar(name).getAttribute("aria-valuetext")) === text, `${name}: ${text}`);
    await says("Memory", "4.0\u00a0GB of 16\u00a0GB");
    await says("Graphics memory", "3.0\u00a0GB of 6\u00a0GB");
    await says(/^Graphics card/, "40%");
    assert.equal(await bar("Graphics memory").getAttribute("aria-valuenow"), "50");

    // The bar has the colour of the look, also right after another one is chosen.
    const colours = new Set();
    for (const style of ["emerald", "burgundy"]) {
      await page.evaluate((style) => {
        fetch("/api/settings", { method: "PATCH", body: JSON.stringify({ style }) });
      }, style);
      await page.locator(`html[data-style=${style}]`).waitFor();
      colours.add(await bar("Memory").evaluate((one) => getComputedStyle(one.firstChild).backgroundColor));
    }
    assert.equal(colours.size, 2);

    // Graphics without memory of its own.
    used = {
      memory: { used: 1 * GB, all: 7.6 * GB },
      card: { name: "Example", used: null, all: 0, load: null },
    };
    await says("Graphics memory", "Shares the computer's memory");
    await says(/^Graphics card/, "Not known here");
    used = { memory: used.memory, card: null };
    await says(/^Graphics card/, "No graphics card found");

    // All settings are one long page.
    await page.evaluate(() => (location.hash = "#/settings/about"));
    await until(
      () => bar("Memory").evaluate((one) => Math.abs(one.getBoundingClientRect().top) > 1500),
      "far",
    );
    await page.waitForTimeout(500);
    const before = asked;
    await page.waitForTimeout(3000);
    assert.equal(asked, before, "nobody looks at it any more");
  });

  it("a path typed while the first folder is still being read stays as it was typed", async (t) => {
    const w = await world(t, { model: "echo" });
    let answer;
    const held = new Promise((done) => (answer = done));
    await w.page.route("**/api/folders", (route) => held.then(() => route.continue()));
    await add(w, "A model file");
    const dialog = w.page.getByRole("dialog");
    const field = dialog.getByLabel("Folder or file");
    await field.focus();
    answer();
    await dialog.locator(".rows button").first().waitFor();
    await w.page.keyboard.insertText(w.engine.data);
    assert.equal(await field.inputValue(), w.engine.data);
  });

  it("a typed path has a button of its own", async (t) => {
    const w = await world(t, { model: "echo" });
    gguf(join(w.engine.data, "wren.gguf"), "Wren 3B");
    await add(w, "A model file");
    const dialog = w.page.getByRole("dialog");
    await dialog.locator(".rows button").first().waitFor();
    const go = dialog.getByRole("button", { name: "Open", exact: true });
    assert.equal(await go.isDisabled(), true, "nothing is typed yet");
    await dialog.getByLabel("Folder or file").fill(join(w.engine.data, "wren.gguf"));
    await go.click();
    await closed(w);
    await w.page.getByRole("button", { name: "More for Wren 3B" }).waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("Use this folder takes the folder that was typed, not the one shown before", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    const folder = join(w.engine.data, "Another drive");
    mkdirSync(folder);
    await page.evaluate(() => (location.hash = "#/settings/backup"));
    await page.getByRole("button", { name: "Change", exact: true }).last().click();
    const dialog = page.getByRole("dialog");
    await dialog.locator(".rows button").first().waitFor();
    const use = dialog.getByRole("button", { name: "Use this folder" });
    await dialog.getByLabel("Folder or file").fill(join(folder, "nowhere"));
    await use.click();
    await dialog.getByRole("alert").waitFor();
    await dialog.getByLabel("Folder or file").fill(folder);
    await use.click();
    await dialog.waitFor({ state: "detached" });
    assert.equal((await settings(w)).backup_folder, folder);
  });

  it("after a model was added on the start page, one goes on writing", async (t) => {
    const { page, engine, problems } = await world(t);
    gguf(join(engine.data, "wren.gguf"), "Wren 3B");
    await page.keyboard.press("Control+K");
    await page.keyboard.type("Add a model");
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("button", { name: /^A model file/ }).click();
    await dialog.getByLabel("Folder or file").fill(join(engine.data, "wren.gguf"));
    await dialog.getByLabel("Folder or file").press("Enter");
    await dialog.waitFor({ state: "detached" });
    await page.waitForFunction(() => document.activeElement?.matches(".box textarea"));
    assert.deepEqual(problems, []);
  });

  it("a model file is used where it is, and missed when it is gone", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    const folder = join(w.engine.data, "Another drive");
    mkdirSync(folder);
    gguf(join(folder, "wren.gguf"), "Wren 3B");
    writeFileSync(join(folder, "broken.gguf"), "nothing");
    await add(w, "A model file");
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Folder or file").fill(folder);
    await dialog.getByLabel("Folder or file").press("Enter");
    await dialog.getByRole("button", { name: /broken/ }).click();
    await dialog.getByRole("alert").filter({ hasText: "isn't a model" }).waitFor();
    await dialog.getByRole("button", { name: /wren/ }).click();
    await closed(w);
    await page.getByText(folder).waitFor();
    await page.getByRole("button", { name: "More for Wren 3B" }).click();
    assert.equal(
      await page.getByRole("menuitem").count(),
      1,
      "L-Ai doesn't offer to delete what it didn't fetch",
    );
    await page.getByRole("menuitem", { name: "Remove" }).click();
    await page.getByText("Wren 3B is removed").waitFor();
    assert.deepEqual(w.problems, []);
  });
});
