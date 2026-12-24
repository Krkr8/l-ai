// L-Ai's own way between two computers, used like a person does: a code here, pasted there.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { link, ownRelay, without } from "./link.mjs";
import { shots, until, world } from "./world.mjs";

const button = (where, name) => where.getByRole("button", { name, exact: true });
const to = (page, hash) => page.evaluate((value) => (location.hash = value), hash);

describe("L-Ai's own way", { skip: without }, () => {
  it("shows the L-Ai of another computer with a code, and is closed again", async (t) => {
    const address = await ownRelay(t);
    const env = { L_AI_LINK: link };
    const [pc, laptop] = await Promise.all([
      world(t, {
        model: "echo",
        chats: [2, 2],
        env,
        page: { permissions: ["clipboard-read", "clipboard-write"] },
      }),
      world(t, { fresh: true, env }),
    ]);
    const devices = pc.page.locator("#devices");
    await to(pc.page, "#/settings/devices");
    await devices.getByText("Other ways").click();
    await devices.getByLabel("Address of your relay").fill("ftp://nothing");
    await button(devices, "Save").click();
    await devices.getByText("This isn't the address of a relay.").waitFor();
    await devices.getByLabel("Address of your relay").fill(address);
    await button(devices, "Save").click();
    await until(
      () => pc.page.evaluate(() => fetch("/api/state").then(async (one) => (await one.json()).devices.relay)),
      "the relay to be kept",
    );
    await button(devices, "Add a device").click();
    const sheet = pc.page.getByRole("dialog");
    await sheet.getByRole("img", { name: "Code for the camera of your phone" }).waitFor();
    await pc.page.waitForTimeout(300);
    await pc.page.screenshot({ path: `${shots}/link-code.png` });
    await button(sheet, "Copy code").click();
    const code = await pc.page.evaluate(() => navigator.clipboard.readText());
    assert.match(code, /^[\w-]{80,}$/);

    const { page, engine } = laptop;
    engine.say({ shell: { tray: true } });
    await button(page, "Use the L-Ai on my other computer").click();
    const field = page.getByLabel(/Code of the other computer/);
    await field.fill(`${code.slice(0, -4)}ab`);
    await button(page, "Connect").click();
    await page.locator(".refused").waitFor();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${shots}/link-paste.png` });
    await field.fill(code);
    await button(page, "Connect").click();
    await page.getByRole("navigation").getByRole("button", { name: "How tides work", exact: true }).click();
    await page.getByText("The Moon pulls on the oceans").first().waitFor();
    await laptop.say("Hello from the train");
    await page.locator(".reply:last-child", { hasText: "Hello from the train" }).waitFor();
    await laptop.finished();
    await sheet.getByText(/was added/).waitFor();
    await pc.page.screenshot({ path: `${shots}/link-added.png` });
    await pc.page.keyboard.press("Escape");
    await devices.getByText("Connected directly").waitFor();
    await pc.page.waitForTimeout(300);
    await pc.page.screenshot({ path: `${shots}/link-list.png` });

    // Removed there: this one can't look in any more, and says so.
    await devices.locator(".sources").getByRole("button", { name: "Remove" }).click();
    await page.getByText(/can't be reached right now/).waitFor({ timeout: 25_000 });
    await to(page, "#/settings/devices");
    await button(page, "Use this computer's own L-Ai").click();
    await page.getByRole("heading", { level: 1 }).waitFor();
    assert.deepEqual(pc.problems, []);
  });
});
