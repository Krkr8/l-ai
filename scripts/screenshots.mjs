// Takes the pictures of the README and the docs again, with invented data and a pretend model.
//
//   npm run build && npx playwright install chromium && npm run screenshots
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { choose, root, world } from "../tests/page/world.mjs";

const out = join(root, "docs/images");
mkdirSync(out, { recursive: true });
const day = (away) => new Date(Date.now() + away * 86_400_000).toLocaleDateString("sv");
const CHATS = [
  "Names for a sailing boat",
  "Why bread rises",
  "A letter to the landlord",
  "Learning the guitar",
  "How tides work",
];
const desk = { viewport: { width: 1200, height: 800 }, deviceScaleFactor: 2, locale: "en-GB" };
const phone = { viewport: { width: 390, height: 780 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true };

const w = await world(undefined, {
  model: "plays",
  labels: { plays: "Qwen3.5 4B" },
  settings: { mode: "light" },
  connectors: { Tasks: "tasks", Web: "web" },
  page: desk,
});
const { page } = w;
const ask = (method, path, body) =>
  page.evaluate(
    async ([method, path, body]) =>
      (await fetch(`/api${path}`, { method, body: body && JSON.stringify(body) })).json(),
    [method, path, body],
  );
const to = (hash) => page.evaluate((value) => (location.hash = value), hash);

/** The same picture in light and dark; the README shows the one that fits the reader. */
async function shoot(name, where = page, of = where) {
  for (const mode of ["light", "dark"]) {
    await ask("PATCH", "/settings", { mode });
    await where.locator(`html[data-mode=${mode}]`).waitFor();
    await where.mouse.move(2, 2);
    await where.waitForTimeout(700);
    await of.screenshot({ path: join(out, `${name}-${mode}.png`) });
  }
}

try {
  const { project } = await ask("POST", "/projects", { name: "Balcony garden" });
  for (const title of ["What grows in the shade", "A plan for the pots"]) {
    const { chat } = await ask("POST", "/chats", { project: project.id });
    await ask("PATCH", `/chats/${chat.id}`, { title });
  }
  for (const title of [...CHATS].reverse()) {
    const { chat } = await ask("POST", "/chats", {});
    await ask("PATCH", `/chats/${chat.id}`, { title });
  }
  await to("#/");

  // A question that is looked up, and a change that waits for a yes.
  const list = `Three things are due before the weekend:

- **Water the tomatoes**, today
- **Return the library books**, tomorrow
- **Call the plumber**, the day after

I can put the bread on your list too:`;
  const bread = { title: "Buy flour and yeast", due_date: day(2), priority: "normal" };
  await w.orders(
    JSON.stringify([
      { say: "", call: ["tasks_list_tasks", { due_to: day(3) }] },
      { say: list, call: ["tasks_create_task", bread] },
      { say: "It is on your list." },
    ]),
  );
  await w.say("What is left to do before the weekend? And I want to bake bread, so I need flour and yeast.");
  const card = page.locator("section.action").last();
  await card.getByText("Do this in Tasks?").waitFor();
  await page.locator(".top .title").waitFor();
  await ask("PATCH", `/chats/${(await page.evaluate(() => location.hash)).split("/").at(-1)}`, {
    title: "Before the weekend",
  });
  await shoot("chat");
  await shoot("card", page, card);

  // The same chat on a phone.
  const small = await w.browser.newContext(phone);
  const pocket = await small.newPage();
  await pocket.goto(await w.engine.ticket());
  await pocket.goto(page.url());
  await pocket.locator("section.action").last().getByText("Do this in Tasks?").waitFor();
  await shoot("phone", pocket);
  await small.close();

  // The six styles, side by side.
  await page.getByRole("button", { name: "Do it", exact: true }).click();
  await w.finished();
  const pieces = [];
  for (const [index, style] of ["graphite", "onyx", "emerald", "burgundy", "petrol", "cognac"].entries()) {
    const mode = index % 2 ? "dark" : "light";
    await ask("PATCH", "/settings", { style, mode });
    await page.locator(`html[data-mode=${mode}][data-style=${style}]`).waitFor();
    await page.waitForTimeout(700);
    pieces.push((await page.screenshot({ type: "png" })).toString("base64"));
  }
  const sheet = await w.browser.newPage({ viewport: { width: 1200, height: 556 }, deviceScaleFactor: 2 });
  await sheet.setContent(
    `<style>body{margin:0;display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
    img{display:block;width:100%;border-radius:10px;box-shadow:inset 0 0 0 1px #8884}</style>` +
      pieces.map((one) => `<img src="data:image/png;base64,${one}">`).join(""),
  );
  await sheet.waitForTimeout(500);
  await sheet.screenshot({ path: join(out, "styles.png"), omitBackground: true });
  await ask("PATCH", "/settings", { style: "graphite", mode: "light" });

  // What a connector can do, before it is used.
  const { ids } = w.connectors;
  await ask("DELETE", `/connectors/${ids.Web}`);
  await to("#/settings/connectors");
  await page.getByRole("button", { name: "Add a connector", exact: true }).click();
  await page.getByLabel("Address").fill(`${w.connectors.address}/web/mcp`);
  await page.getByRole("dialog").getByLabel("Name", { exact: true }).fill("Web");
  await page.getByRole("dialog").locator("button.main").click();
  await page.getByText("This is what Web can do").waitFor();
  await page.addStyleTag({ content: ".sheet { border-radius: 0 !important }" }).catch(() => undefined);
  await shoot("connector", page, page.getByRole("dialog"));
  await page.getByRole("button", { name: "Use it like this", exact: true }).click();

  // A scheduled message that fits the hour in the picture.
  await to("#/today");
  await page.getByRole("button", { name: new Date().getHours() < 12 ? /^Morning/ : /^Evening/ }).click();
  await page.getByRole("dialog").getByText("List tasks").first().waitFor();
  await page.getByRole("button", { name: "More", exact: true }).click();
  await choose(page, page.getByLabel("Days it should cover"), "The day after too");
  await page.getByRole("button", { name: "Save and send one now", exact: true }).click();
  await page.locator(".facts li").first().waitFor();
  await w.finished();
  await page.getByText("Web is ready").waitFor({ state: "detached" }); // a word in passing, from before
  await shoot("today");
} finally {
  await w.close();
}
process.exit(0);
