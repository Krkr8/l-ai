// How the screens of L-Ai's own way between devices look.
import { link, ownRelay, without } from "./link.mjs";
import { everyLook } from "./looks.mjs";

const button = (where, name) => where.getByRole("button", { name, exact: true });

if (!without)
  everyLook(
    "own way",
    async (t) => {
      const env = { L_AI_LINK: link, L_AI_TEST_RELAY: await ownRelay(t) };
      return {
        env,
        devices: [
          ["iPhone", 240],
          ["The old laptop in the kitchen, beside the window to the garden", 7_200],
        ],
      };
    },
    async ({ page, engine }, { look }) => {
      const part = page.locator("#devices");
      await page.goto(`${engine.address}/#/settings/devices`);
      await part.getByText("iPhone", { exact: true }).waitFor();
      await look("devices");
      const relay = await page.evaluate(() =>
        fetch("/api/state").then(async (one) => (await one.json()).devices.relay),
      );
      if (!relay) {
        await part.getByText("Other ways").click();
        await part.getByLabel("Address of your relay").fill(engine.env.L_AI_TEST_RELAY);
        await button(part, "Save").click();
        await page.waitForFunction(() =>
          fetch("/api/state").then(async (one) => (await one.json()).devices.relay !== ""),
        );
      }
      await look("other-ways");
      await button(part, "Add a device").click();
      const sheet = page.getByRole("dialog");
      await sheet.getByRole("img", { name: "Code for the camera of your phone" }).waitFor();
      await look("add");
      await page.keyboard.press("Escape");
      await button(part, "Use the L-Ai on my other computer").click();
      await page.getByLabel("Code of the other computer").fill("not a code");
      await button(page, "Connect").click();
      await page.locator(".refused").waitFor();
      await look("paste");
      await page.keyboard.press("Escape");
    },
  );
