// Speaking instead of typing: with the browser's microphone, and with the one that the engine opens for the window.
import assert from "node:assert/strict";
import { chmodSync, existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, it } from "node:test";
import { choose, python, shots, until, world } from "./world.mjs";

const SAID = "Remind me to water the plants";
// Chromium's own stand-in for a microphone, which beeps.
const beeps = ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"];
const chromium = (process.env.L_AI_BROWSER ?? "chromium") === "chromium";
const windows = process.platform === "win32";
const button = (where, name) => where.getByRole("button", { name, exact: true });

describe("Speaking", { concurrency: 2, skip: windows && "the stand-ins are scripts" }, () => {
  it("writes down what was said where the cursor is", { skip: !chromium }, async (t) => {
    const w = await world(t, { speech: SAID, args: beeps, model: "echo", chats: [2, 2] });
    const { page } = w;
    const field = page.getByLabel("Message", { exact: true });
    await field.fill("Hello. Thanks!");
    await field.evaluate((area) => area.setSelectionRange(6, 6));
    await button(page, "Speak").click();
    const listening = page.getByRole("group", { name: "Listening" });
    /** It beeps once in a second, and a slow computer needs a moment until it hears that. */
    const sound = async () => {
      await listening.waitFor();
      const loud = (all) => all.some((one) => new DOMMatrix(getComputedStyle(one).transform).d > 0.4);
      await until(() => page.locator(".bars i").evaluateAll(loud), "bars that show the sound");
      await page.waitForTimeout(300);
    };
    await sound();
    assert.equal(await page.locator(".picker-button").isVisible(), false, "the row belongs to it");
    await page.screenshot({ path: `${shots}/speech-listening.png` });
    await page.keyboard.press("Enter"); // the button for "done" has the focus
    await page.getByText("Writing it down…").waitFor();
    await page.screenshot({ path: `${shots}/speech-writing.png` });
    await until(async () => (await field.inputValue()) === `Hello. ${SAID} Thanks!`, "the words");
    assert.equal(await field.evaluate((area) => area === document.activeElement), true);
    await page.keyboard.type(",");
    assert.equal(await field.inputValue(), `Hello. ${SAID}, Thanks!`);

    await button(page, "Speak").click();
    await listening.waitFor();
    await page.keyboard.press("Escape");
    await listening.waitFor({ state: "detached" });
    assert.equal(await field.inputValue(), `Hello. ${SAID}, Thanks!`, "discarded");
    // The focus goes back to the button. Before that, the key that empties the field below would be lost.
    const focused = (one) => one === document.activeElement;
    await until(() => button(page, "Speak").evaluate(focused), "the focus on the button");

    // Said in one chat, and written down while another one is open.
    await field.fill("");
    await button(page, "Speak").click();
    await sound();
    await button(page, "Done").click();
    await page.locator(".side .chat .open").first().click();
    await page.waitForTimeout(1500);
    assert.equal(await field.inputValue(), "");
    await page.evaluate(() => (location.hash = "#/"));
    await until(async () => (await field.inputValue()) === SAID, "the words in the chat they were meant for");

    // The page was left, and is back before the words are.
    await field.fill("Hello.");
    let go;
    const held = new Promise((done) => (go = done));
    await page.route("**/api/speech", (route) => held.then(() => route.continue()));
    await button(page, "Speak").click();
    await sound();
    await button(page, "Done").click();
    await page.evaluate(() => (location.hash = "#/settings"));
    await page.getByRole("heading", { name: "Settings" }).waitFor();
    await page.evaluate(() => (location.hash = "#/"));
    await field.waitFor();
    go();
    await until(async () => (await field.inputValue()) === `Hello. ${SAID}`, "the words in the new box");
    assert.deepEqual(w.problems, []);
  });

  it("lets the engine listen for a window that can't", async (t) => {
    const folder = mkdtempSync(join(tmpdir(), "l-ai-microphone-"));
    t.after(() => rmSync(folder, { recursive: true, force: true }));
    const recorder = join(folder, "recorder");
    const open = join(folder, "open");
    writeFileSync(
      recorder,
      `#!${python}
import array, math, os, signal, sys, time
open(${JSON.stringify(open)}, "w").close()
def end(*_):
    os.remove(${JSON.stringify(open)})
    os._exit(0)
signal.signal(signal.SIGTERM, end)
while True:
    sys.stdout.buffer.write(array.array("h", (int(9000 * math.sin(at / 9)) for at in range(1600))).tobytes())
    sys.stdout.flush()
    time.sleep(0.1)
`,
    );
    chmodSync(recorder, 0o755);
    const w = await world(t, { speech: SAID, env: { L_AI_MICROPHONE: recorder } });
    const { page } = w;
    w.engine.say({ shell: { tray: true } });
    const field = page.getByLabel("Message", { exact: true });
    await page.evaluate(() => Object.defineProperty(navigator, "mediaDevices", { value: undefined }));
    await button(page, "Speak").click();
    await until(() => existsSync(open), "the recorder");
    await page.waitForTimeout(1200);
    await page.screenshot({ path: `${shots}/speech-window.png` });
    await button(page, "Done").click();
    await until(async () => (await field.inputValue()) === SAID, "the words");
    assert.equal(existsSync(open), false, "nothing listens any more");
    await button(page, "Speak").click();
    await until(() => existsSync(open), "the recorder");
    await button(page, "Discard").click();
    await until(() => !existsSync(open), "the end of the recorder");
    assert.equal(await field.inputValue(), SAID);
    assert.deepEqual(w.problems, []);
  });

  it("says what it needs first, and which language is spoken", { skip: !chromium }, async (t) => {
    const w = await world(t, { args: beeps });
    const { page } = w;
    await button(page, "Speak").click();
    const sheet = page.getByRole("dialog");
    await sheet.getByText("Needs a download first").waitFor();
    await button(sheet, "Download").waitFor();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${shots}/speech-first.png` });
    const german = { ar: "الألمانية", de: "Deutsch" }[process.env.L_AI_LANGUAGE] ?? "German";
    await choose(page, sheet.getByRole("combobox"), german);
    await page.keyboard.press("Escape");
    await page.evaluate(() => (location.hash = "#/settings/speaking"));
    await page.locator("#speaking").getByText(german).waitFor();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${shots}/speech-settings.png` });
    assert.deepEqual(w.problems, []);
  });
});
