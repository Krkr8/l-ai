// Measures how smooth the page is, in a chat with 1,000 messages. Fails when a number is too high.
//
//   node tests/page/smooth.mjs       in Chromium, with a real window, so that the real screen sets the pace
import { install, Report } from "./meter.mjs";
import { world } from "./world.mjs";

process.env.L_AI_SHOW ??= "1";
const w = await world(null, { model: "steady", chats: [40, 30, 1000, 60] });
const { page } = w;
const report = new Report();
await page.evaluate(install);
const start = (blocks) => page.evaluate((all) => window.meter.start(all), blocks);
const end = () => page.evaluate(() => window.meter.end());

await page.locator(".side .chat .open").nth(1).click();
await page.locator(".reply").last().waitFor();
await page.waitForTimeout(500);
await start(true);
await page.evaluate(() => window.meter.spoil());
await page.waitForTimeout(500);
report.proof(await end());

await w.say("Tell me a lot");
await page.locator(".reply[data-arriving] .markdown").waitFor();
await start(true);
await page.waitForTimeout(6000);
report.moved("a reply arriving", await end());
await start();
await page.waitForTimeout(2000);
report.frames("a reply arriving", await end());

await start();
const field = page.getByLabel("Message", { exact: true });
await field.pressSequentially("Typing while it writes, quickly and for a while. ", { delay: 45 });
report.frames("typing", await end());

await start();
for (let number = 0; number < 4; number++) {
  await page.locator(".top .title").click();
  await page.waitForTimeout(260);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(260);
}
for (let number = 0; number < 2; number++) {
  await page.keyboard.press("Control+k");
  await page.waitForTimeout(350);
  await page.keyboard.press("Escape");
  await page.waitForTimeout(300);
}
report.frames("menus and search", await end());

const box = await page.locator(".conversation").boundingBox();
await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
const wheel = async (times, by) => {
  for (let number = 0; number < times; number++) {
    await page.mouse.wheel(0, by);
    await page.waitForTimeout(12);
  }
};
const first = () => page.locator(".column [data-message]").first().getAttribute("data-message");
const before = await first();
await start();
await wheel(150, -160);
await wheel(100, 160);
report.frames("scrolling", await end());
if ((await first()) === before) throw new Error("no older messages were shown");
const top = () => page.locator(".conversation").evaluate((one) => one.scrollTop);
const place = await top();
await page.waitForTimeout(500);
report.check("moves by itself after scrolling up, in pixels", Math.abs((await top()) - place), 0);
await page.getByRole("button", { name: "Stop", exact: true }).click(); // it was still writing all the time

const times = [];
for (const row of [3, 1, 2, 3, 1, 0, 1]) {
  await page.locator(".side .chat .open").nth(row).hover();
  times.push(await page.evaluate((index) => window.meter.open(index), row));
  await page.waitForTimeout(200);
}
console.log(`         switching: ${times.map((one) => one.toFixed(0)).join(", ")} ms`);
report.check("switching to another chat in ms", Math.max(...times), 100);

await w.close();
process.exit(report.failed ? 1 : 0);
