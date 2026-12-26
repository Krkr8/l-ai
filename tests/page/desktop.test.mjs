// What the desktop app adds to the page: its settings, the quick box, and newer versions. The test plays the shell.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { shots, until, world } from "./world.mjs";

const button = (where, name) => where.getByRole("button", { name, exact: true });
const wished = (w, what) => until(() => w.engine.wished.find((one) => one.do === what), `"${what}"`);

describe("desktop", { concurrency: process.env.CI ? 2 : 4 }, () => {
  it("is set up in Settings", async (t) => {
    const w = await world(t, {});
    const { page, engine } = w;
    await page.evaluate(() => (location.hash = "#/settings/desktop"));
    assert.deepEqual([engine.desktop.keep, engine.desktop.start], [true, false]);
    await page.getByRole("switch", { name: "Start with the computer" }).click();
    await page.getByRole("switch", { name: "Keep running when the window is closed" }).click();
    await until(() => engine.desktop.start && !engine.desktop.keep, "the shell to know");
    // Other keys for the quick box
    engine.say({ shell: { shortcut: "works" } });
    await button(page, "Ctrl + Alt + Space").or(page.getByLabel("Quick box")).first().click();
    await page.getByText("Press the keys you want").waitFor();
    await page.keyboard.press("Control+Shift+KeyJ");
    await until(() => engine.desktop.keys === "Ctrl+Shift+J", "the new keys");
    await page.getByText("Ctrl + Shift + J", { exact: true }).waitFor();
    engine.say({ shell: { shortcut: "taken" } });
    await page.getByText("Another program uses Ctrl + Shift + J already. Choose other keys.").waitFor();
    await button(page, "Switch the quick box off").click();
    await until(() => engine.desktop.keys === null, "no keys");
    // Where the desktop has to listen to the keys itself
    engine.say({ shell: { shortcut: "impossible", program: "/home/kim/My Apps/L-Ai.AppImage" } });
    await page.getByText("'/home/kim/My Apps/L-Ai.AppImage' --quick").waitFor();
    await button(page, "Quit L-Ai").click();
    await wished(w, "quit");
    assert.deepEqual(w.problems, []);
  });

  it("shows everything larger or smaller, from the settings and with the keys of a browser", async (t) => {
    const w = await world(t, {});
    const { page, engine } = w;
    await page.evaluate(() => (location.hash = "#/settings/desktop"));
    const size = page.getByRole("combobox", { name: "Size" });
    const now = async (zoom) => {
      await until(() => engine.desktop.zoom === zoom, `the shell to know about ${zoom}%`);
      await size.getByText(`${zoom}%`, { exact: true }).waitFor();
    };
    await size.click();
    await page.getByRole("option", { name: "125%" }).click();
    await now(125);
    // A browser has these keys already, so the page leaves them alone there.
    await page.keyboard.press("Control+-");
    await page.evaluate(() => (window.inDesktopApp = true));
    await page.keyboard.press("Control+Equal");
    await now(150);
    await page.keyboard.press("Control+-");
    await now(125);
    await page.keyboard.press("Control+Digit0");
    await now(100);
    // At the end of the list nothing is left to change.
    for (const zoom of [90, 80, 80]) {
      await page.keyboard.press("Control+NumpadSubtract");
      await now(zoom);
    }
    await page.keyboard.press("Control+NumpadAdd");
    await now(90);
    assert.deepEqual(w.problems, []);
  });

  it("offers a newer version, and installs it after a click only", async (t) => {
    const w = await world(t, {});
    const { page, engine } = w;
    await page.evaluate(() => (location.hash = "#/settings/about"));
    await button(page, "Check for updates").click();
    await wished(w, "look");
    engine.say({ shell: { update: { state: "unreachable" } } });
    await page.getByText("The download place can't be reached right now.").waitFor();
    const update = {
      version: "2.0.0",
      notes: "- Calmer colours\n- [More](https://example.org)",
      by_hand: false,
    };
    engine.say({ shell: { update: { ...update, state: "found" } } });
    await page.getByRole("heading", { name: "L-Ai 2.0.0 is here" }).waitFor();
    await page.getByText("Calmer colours").waitFor();
    await page.getByRole("navigation").getByText("Update to 2.0.0").waitFor();
    await page.screenshot({ path: `${shots}/m7-update.png` });
    assert.ok(!engine.wished.some((one) => one.do === "install"));
    await button(page, "Install and restart").click();
    await wished(w, "install");
    engine.say({ shell: { update: { ...update, state: "fetching", part: 40 } } });
    await page.getByText("Downloading, 40%").waitFor();
    engine.say({ shell: { update: { ...update, state: "failed", why: "not_signed" } } });
    await page.getByRole("alert").getByText("The download isn't signed by L-Ai").waitFor();
    await button(page, "Install and restart").waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("has a quick box that sends with Enter, hides with Esc, and goes on in the main window", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page, engine } = w;
    await page.setViewportSize({ width: 680, height: 120 });
    await page.evaluate(() => (location.hash = "#/quick"));
    await page.reload();
    const box = page.getByRole("textbox");
    await box.waitFor();
    const { height } = await wished(w, "size");
    assert.ok(height > 60 && height < 140, `it wants ${height} pixels`);
    await box.fill("one\ntwo\nthree\nfour");
    await until(() => engine.wished.at(-1).height > height + 40, "more room for more lines");
    await box.fill("Hello from here");
    await box.press("Enter");
    await until(() => engine.wished.at(-1).height > 400, "room for the conversation");
    await page.setViewportSize({ width: 680, height: 540 });
    await page.getByText("Hello from here").first().waitFor();
    await page.locator("[data-message]").nth(1).waitFor();
    await page.screenshot({ path: `${shots}/m7-quick.png` });
    await box.press("Escape");
    await wished(w, "hide");
    await button(page, "Open in L-Ai").click();
    const { to } = await wished(w, "open");
    const { chats } = await page.evaluate(() => fetch("/api/state").then((answer) => answer.json()));
    assert.ok(chats.some((one) => to === `#/chat/${one.id}`));
    await button(page, "New chat").click();
    await until(() => engine.wished.at(-1).height === height, "the small size again");
    assert.equal(await page.locator("[data-message]").count(), 0);
    assert.deepEqual(w.problems, []);
  });
});
