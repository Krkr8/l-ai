// Scheduled messages and the Today chat in every style, light and dark, at a desk and on a phone.
import { change, everyLook } from "./looks.mjs";

const plan = { model: "speaks", connectors: { Tasks: "tasks", "My mail": "notes" } };

everyLook("today", plan, async (w, { mode, look }) => {
  const { page } = w;
  const to = (hash) => page.evaluate((value) => (location.hash = value), hash);
  const button = (name) => page.getByRole("button", { name, exact: true });
  await to("#/today");
  if (mode === "light") {
    await page.getByText("Messages that come by themselves").waitFor();
    await look("today-start");
    await page.getByRole("button", { name: /Morning/ }).click();
    const tasks = page.getByRole("dialog").getByLabel("Tasks", { exact: true });
    await tasks.waitFor();
    await page.getByText("List tasks").first().waitFor();
    await look("schedule");
    await button("More").click();
    await button("Send one now").or(button("Save and send one now")).scrollIntoViewIfNeeded();
    await look("schedule-more");
    await page.getByLabel("Days it should cover").click();
    await look("schedule-list");
    await page.getByRole("option").last().click();
    await w.orders("Good morning! Today it is [1]. Tomorrow comes [2], and on the day after that [3].");
    await button("Save and send one now").click();
  }
  await page.getByRole("heading", { name: "Morning" }).waitFor();
  await page.locator(".facts li").first().waitFor();
  await look("today");
  if (mode === "light") {
    await change(page, { paused: true });
    await page.waitForTimeout(100);
  }
  await to("#/settings/scheduled");
  await page.getByText("Tell me on the desktop").waitFor();
  await look("schedules");
});
