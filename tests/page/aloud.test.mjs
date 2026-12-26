// Reading a reply aloud: with the browser's own sound, and with the loudspeakers that the engine opens for the window.
import assert from "node:assert/strict";
import { chmodSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, it } from "node:test";
import { choose, python, shots, until, world } from "./world.mjs";

const windows = process.platform === "win32";
const REPLY = [
  "**Bread** rises twice. The first time takes two hours, and the second one is shorter.",
  "```\nnobody.wants(this)\n```",
  "- Knead it well\n- Keep it warm ([example.org](https://example.org))",
  "Then it goes into the oven, where it stays until it sounds hollow. ".repeat(6),
].join("\n\n");
const button = (where, name) => where.getByRole("button", { name, exact: true });
const lines = (path) =>
  existsSync(path)
    ? readFileSync(path, "utf8")
        .trim()
        .split("\n")
        .map((one) => JSON.parse(one))
    : [];

/** Asks for the reply, and notes how long every sound is that the page plays. */
async function begin(t, plan = {}) {
  const w = await world(t, { voice: true, model: "speaks", chats: [2], ...plan });
  await w.page.evaluate(() => {
    window.heard = [];
    const start = AudioBufferSourceNode.prototype.start;
    AudioBufferSourceNode.prototype.start = function (...more) {
      window.heard.push(this.buffer.duration);
      return start.apply(this, more);
    };
  });
  await w.orders(plan.reply ?? REPLY);
  await w.say("How do I bake bread?");
  await w.finished();
  const asked = () => lines(join(w.engine.data, "voice/asked"));
  return { ...w, asked, heard: () => w.page.evaluate(() => window.heard.length) };
}

describe("Reading aloud", { concurrency: 3, skip: windows && "the stand-ins are scripts" }, () => {
  it("reads a reply in pieces, one after the other, and ends by itself", async (t) => {
    const w = await begin(t, {
      reply: "**One** is short. Two is short as well, and says a little more.\n\n`Three`",
    });
    await button(w.reply(), "Read aloud").click();
    await button(w.reply(), "Stop reading").waitFor();
    await until(async () => (await w.heard()) === 2, "both pieces");
    await button(w.reply(), "Read aloud").waitFor();
    assert.deepEqual(
      w.asked().map((one) => [one.text, one.language, one.small]),
      [
        ["One is short.", "en", false],
        ["Two is short as well, and says a little more.\nThree.", "en", false],
      ],
    );
    assert.deepEqual(w.problems, []);
  });

  it("stops when it is told to, when the chat is left, and when another reply is read", async (t) => {
    const w = await begin(t);
    const { page } = w;
    await button(w.reply(), "Read aloud").click();
    await until(async () => (await w.heard()) === 2, "the second piece");
    await page.mouse.move(0, 0);
    await page.screenshot({ path: `${shots}/aloud.png` });
    await button(w.reply(), "Stop reading").click();
    await button(w.reply(), "Read aloud").waitFor();
    const before = w.asked().length;
    await page.waitForTimeout(1500);
    assert.equal(await w.heard(), 2);
    assert.equal(w.asked().length, before, "nothing more is asked for");
    assert.ok(!w.asked().some((one) => /nobody|example/.test(one.text)), "no code and no addresses");

    await button(w.reply(), "Read aloud").click();
    await until(async () => (await w.heard()) === 3, "a piece");
    await w.orders("Another answer.");
    await w.say("And cake?");
    await until(async () => (await page.locator(".reply").count()) === 2, "the other reply");
    await w.finished();
    await button(w.reply(), "Read aloud").click();
    await until(() => w.asked().at(-1).text === "Another answer.", "the other reply");
    await page.waitForTimeout(700);
    assert.equal(await button(page.locator(".reply").first(), "Read aloud").count(), 1, "only one at a time");

    await button(page.locator(".reply").first(), "Read aloud").click();
    await button(page.locator(".reply").first(), "Stop reading").waitFor();
    await page.locator(".side .chat .open").nth(1).click();
    await page.waitForTimeout(500);
    const then = await w.heard();
    await page.waitForTimeout(2000);
    assert.equal(await w.heard(), then, "nothing is heard of a chat that isn't open");
    assert.deepEqual(w.problems, []);
  });

  it("lets the engine play it for a window that can't", async (t) => {
    const folder = mkdtempSync(join(tmpdir(), "l-ai-speaker-"));
    t.after(() => rmSync(folder, { recursive: true, force: true }));
    const player = join(folder, "player");
    const played = join(folder, "played");
    writeFileSync(
      player,
      `#!${python}
import json, sys, time
size = len(sys.stdin.buffer.read())
with open(${JSON.stringify(played)}, "a") as file:
    file.write(json.dumps({"rate": int(sys.argv[1]), "seconds": size / 88200}) + "\\n")
time.sleep(size / 88200)
`,
    );
    chmodSync(player, 0o755);
    const w = await begin(t, { env: { L_AI_SPEAKER: player } });
    w.engine.say({ shell: { tray: true } });
    await button(w.reply(), "Read aloud").click();
    await until(() => lines(played).length === 2, "the second piece");
    await button(w.reply(), "Stop reading").click();
    await w.page.waitForTimeout(1500);
    assert.equal(lines(played).length, 2, "it is quiet");
    assert.equal(lines(played)[0].rate, 44_100);
    assert.equal(await w.heard(), 0, "not from the page as well");
    assert.deepEqual(w.problems, []);
  });

  it("says when it doesn't speak the language", async (t) => {
    const w = await begin(t, { reply: "面包敲起来有空洞的声音就好了。" });
    await button(w.reply(), "Read aloud").click();
    await w.page.getByText("The voice doesn't speak this language.").waitFor();
    await button(w.reply(), "Read aloud").waitFor();
  });

  it("says what it needs first, and lets one choose a voice", async (t) => {
    const without = await begin(t, { voice: false, reply: "Hello." });
    await button(without.reply(), "Read aloud").click();
    const sheet = without.page.getByRole("dialog");
    await sheet.getByText("Needs a download first").waitFor();
    await button(sheet, "Download").waitFor();
    await without.page.waitForTimeout(300);
    await without.page.screenshot({ path: `${shots}/aloud-first.png` });
    assert.deepEqual(without.problems, []);

    const w = await world(t, { voice: true });
    const { page } = w;
    await page.evaluate(() => (location.hash = "#/settings/aloud"));
    const part = page.locator("#aloud");
    await choose(page, part.getByRole("combobox"), "Low 2");
    await part.getByText("Low 2").waitFor();
    await button(part, "Try it").click();
    await button(part, "Stop reading").waitFor();
    await page.screenshot({ path: `${shots}/aloud-settings.png` });
    await button(part, "Try it").waitFor();
    const asked = lines(join(w.engine.data, "voice/asked"));
    assert.deepEqual([asked.length, asked[0].voice], [1, 6]);
    assert.deepEqual(w.problems, []);
  });
});
