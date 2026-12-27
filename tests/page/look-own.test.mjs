// The tools that L-Ai brings along, in every style, light and dark, at a desk and on a phone.
import { everyLook } from "./looks.mjs";

const chromium = process.platform !== "win32" && (process.env.L_AI_BROWSER ?? "chromium") === "chromium";
const plan = {
  model: "doer",
  connectors: {},
  programs: true,
  voice: 60, // until it is stopped
  ...(chromium
    ? { speech: "Hello", args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"] }
    : {}),
  reminders: [
    ["Take the bread out of the oven", 1],
    ["Call the plumber about the tap in the kitchen, and ask for a day in the new year", 90_000],
  ],
};
const table = "Month,Rain\nMarch,41\nApril,58\nMay,63\n";
const code = `rain = {"March": 41, "April": 58, "May": 63}
wettest = max(rain, key=rain.get)
print(f"{wettest}: {rain[wettest]} mm, {sum(rain.values())} mm in all")`;

everyLook("own tools", plan, async (w, { mode, look }) => {
  const { page } = w;
  const to = (hash) => page.evaluate((value) => (location.hash = value), hash);
  const card = page.locator("section.action").last();
  const no = () => card.locator(".buttons .button:not(.main)").click();
  await page.locator(".reminded > div").waitFor();
  if (chromium) {
    await page.locator(".mic").click();
    await page.locator(".speak .bars").waitFor();
    await page.waitForTimeout(1000);
    await look("own-speaking");
    await page.keyboard.press("Escape");
    await page.locator(".mic").waitFor();
  }
  if (mode === "light") {
    await page.evaluate(() =>
      fetch("/api/connectors/l-ai-programs", { method: "PATCH", body: JSON.stringify({ on: true }) }),
    );
    await w.orders(`call save_file ${JSON.stringify({ name: "rain.csv", text: table })}`);
    await w.say("Save the rain of this spring as a file for me.");
    await card.locator(".buttons").waitFor();
    await look("own-save");
    await no();
    await w.finished();
    await w.orders(`call run_program ${JSON.stringify({ code })}`);
    await w.say("Run a program that finds the wettest month in this list.");
    await page.locator("[data-tool=run_program] .buttons").waitFor();
    await look("own-program");
    await no();
    await w.finished();
    await page.locator(".reply").last().getByRole("button", { name: "Read aloud" }).click();
    await page.locator("[data-reading]:not([aria-busy])").waitFor();
    await look("own-reading");
    await page.getByRole("button", { name: "Stop reading" }).click();
  }
  await to("#/settings/aloud");
  await page.locator("#aloud").getByRole("combobox").waitFor();
  await look("own-aloud");
  await to("#/connector/l-ai-reminders");
  await page.locator(".reminders li").nth(1).waitFor();
  await look("own-reminders");
  await to("#/connector/l-ai-calendar");
  await page.locator(".settings .setting .button").first().click();
  await page.getByRole("dialog").locator("input").waitFor();
  await look("own-calendar");
  await page.keyboard.press("Escape");
  await page.getByRole("dialog").waitFor({ state: "detached" });
  await to("#/settings/connectors");
  await page.locator("#connectors li").nth(11).waitFor();
  await look("own-list");
  await to("#/");
});
