// What was done with chats, in every style, light and dark, at a desk and on a phone.
import { everyLook } from "./looks.mjs";

everyLook("chats", { model: "echo", chats: [2, 2, 2, 2, 2] }, async (w, { look }) => {
  const { page } = w;
  const to = (hash) => page.evaluate((value) => (location.hash = value), hash);
  await page.evaluate(async () => {
    const { chats } = await (await fetch("/api/state")).json();
    for (const one of chats.slice(0, 2)) await fetch(`/api/chats/${one.id}`, { method: "DELETE" });
  });
  await to("#/chats");
  await page.getByRole("checkbox", { name: "Choose all" }).waitFor();
  await page.locator(".many input").first().check();
  await look("all-chats");
  await to("#/deleted");
  await page.locator(".deleted li").nth(1).waitFor();
  await look("deleted");
  await page.locator(".deleted .icon").first().click();
  await page.getByRole("dialog").waitFor();
  await look("deleted-sure");
  await page.keyboard.press("Escape");
  await page.getByRole("dialog").waitFor({ state: "detached" });
  await to("#/temporary");
  await page.locator(".start p").waitFor();
  await look("temporary-start");
  await page.getByRole("textbox").fill("What can I give a friend who has everything?");
  await page.locator("button[type=submit]").click();
  await page.locator(".reply:not([data-arriving])").waitFor();
  await look("temporary");
});

everyLook("next message", { model: "slow" }, async (w, { look }) => {
  const { page } = w;
  const send = page.getByRole("button", { name: "Send", exact: true });
  await page.evaluate(() => (location.hash = "#/"));
  await page.getByRole("textbox").fill("How do tides work?");
  await send.click();
  await page.getByRole("button", { name: "Stop", exact: true }).waitFor();
  await page
    .locator("input[type=file]")
    .first()
    .setInputFiles({
      name: "harbour.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("High water at 6."),
    });
  await page.getByRole("textbox").fill("And why are there two of them every day, one higher than the other?");
  await send.click();
  await page.locator(".ahead").waitFor();
  await page.getByRole("textbox").fill("Also");
  await look("ahead");
  await page.getByRole("button", { name: "Stop", exact: true }).click();
  await page.locator(".ahead").getByText("Not sent yet").waitFor();
});
