// What the desktop app adds, in every style, light and dark: its settings, a newer version, the details for a report, and the quick box.
import { everyLook } from "./looks.mjs";

const update = {
  version: "2.0.0",
  notes:
    "- Calmer colours in the sidebar\n- Long chats open **faster**\n\n[All changes](https://example.org)",
  by_hand: false,
};

everyLook("desktop", { model: "speaks" }, async (w, { small, mode, look }) => {
  const { page, engine } = w;
  const to = (hash) => page.evaluate((value) => (location.hash = value), hash);
  const say = (shell) => engine.say({ shell });
  const light = mode === "light";
  if (small) {
    // A narrow window on the computer; on a phone none of this is there.
    say({ shortcut: "impossible", program: "/home/kim/My Apps/L-Ai.AppImage" });
  } else say({ shortcut: light ? "works" : "taken" });
  await to("#/settings/desktop");
  await page.getByText("Start with the computer").waitFor();
  await page.evaluate(() => document.getElementById("desktop").scrollIntoView());
  await look("desktop");
  say({ update: light ? { ...update, state: "found" } : { ...update, state: "fetching", part: 40 } });
  await to("#/settings/about");
  await page.getByRole("heading", { name: "L-Ai 2.0.0 is here" }).waitFor();
  await page.evaluate(() => document.getElementById("about").scrollIntoView());
  await look("newer");
  say({ update: { state: "none" } });
  await page.getByRole("button", { name: "Show details" }).click();
  await page.locator(".report").waitFor();
  await look("report");
  await page.keyboard.press("Escape");
  await page.locator(".report").waitFor({ state: "detached" });
  if (small) return;
  const before = page.viewportSize();
  await page.setViewportSize({ width: 696, height: 560 });
  await to("#/quick");
  await page.reload();
  const box = page.getByRole("textbox");
  await box.waitFor();
  await look("quick");
  await page.evaluate(() =>
    fetch("/api/prompts", {
      method: "POST",
      body: JSON.stringify({ name: "Short version", text: "Say this in half the words:" }),
    }),
  );
  await box.fill("/sh");
  await page.getByRole("option", { name: "Short version" }).first().waitFor();
  await look("quick-prompts");
  await w.orders("**Pebble**, if she is small and round. **Linnet** suits a light and quick one.");
  await box.fill("What is a good name for a small boat?");
  await box.press("Enter");
  await page.locator("[data-message]").nth(1).waitFor();
  await page.waitForTimeout(700);
  await look("quick-chat");
  await page.setViewportSize(before);
  await to("#/");
  await page.reload();
});
