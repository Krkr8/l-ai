// Answering to one passage: marking it brings a button, and the passage goes along with the next message.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { shots, until, world } from "./world.mjs";

const box = (page) => page.getByLabel("Message", { exact: true });
const button = (page) => page.locator(".reply-to");
const focused = (page) => box(page).evaluate((one) => one === document.activeElement);

/** Where words stand on the screen. */
const place = (page, words, which = "last") =>
  page.evaluate(
    ([words, which]) => {
      const walker = document.createTreeWalker(document.querySelector(".conversation"), NodeFilter.SHOW_TEXT);
      const found = [];
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        const at = node.nodeValue.indexOf(words);
        if (at < 0) continue;
        const range = new Range();
        range.setStart(node, at);
        range.setEnd(node, at + words.length);
        const { left, right, top, bottom } = range.getBoundingClientRect();
        found.push({ left, right, y: (top + bottom) / 2 });
      }
      return which === "last" ? found.at(-1) : found[0];
    },
    [words, which],
  );

/** Marks from one word to another with the mouse, like a person does. */
async function mark(page, from, to = from, which) {
  const [start, end] = [await place(page, from, which), await place(page, to)];
  await page.mouse.move(start.left + 0.2, start.y);
  await page.mouse.down();
  await page.mouse.move((start.left + end.right) / 2, (start.y + end.y) / 2, { steps: 4 });
  await page.mouse.move(end.right - 0.2, end.y, { steps: 4 });
  assert.equal(await button(page).count(), 0, "not before the mouse lets go");
  await page.mouse.up();
}

const quotes = async (w) =>
  (await w.log()).map((one) => JSON.stringify(one.body.messages)).filter((text) => text.includes("<quote>"));

describe("answering to one passage", { concurrency: process.env.CI ? 2 : 4 }, () => {
  it("quotes what was marked, sends it along, and leads back to it", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await w.say("The beans go in on Monday and the peas on Friday.");
    await w.finished();
    await mark(page, "peas on Friday");
    await button(page).waitFor();
    const [there, words] = [await button(page).boundingBox(), await place(page, "peas on Friday")];
    assert.ok(
      there.y + there.height <= words.y && there.y > words.y - 70,
      "the button is close above the words",
    );
    await page.waitForTimeout(200);
    await page.screenshot({ path: `${shots}/quote-button.png` });
    await button(page).click();
    await until(() => focused(page), "the box to have the focus");
    assert.equal(await page.locator(".quoting p").innerText(), "peas on Friday");
    assert.equal(await button(page).count(), 0);
    await page.keyboard.type("Why so late?");
    await page.waitForTimeout(200);
    await page.screenshot({ path: `${shots}/quote-box.png` });
    await page.keyboard.press("Enter");
    await until(
      () =>
        page
          .locator(".said")
          .count()
          .then((count) => count === 2),
      "the message",
    );
    await w.finished();
    assert.equal(await page.locator(".quoting").count(), 0);
    assert.match(await page.locator(".said").last().locator(".quoted").innerText(), /peas on Friday/);
    assert.equal((await quotes(w)).length, 1);
    assert.match(
      (await quotes(w))[0],
      /passage of your earlier reply:\]\\n<quote>\\npeas on Friday\\n<\/quote>/,
    );
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${shots}/quote-sent.png` });

    await page.locator(".quoted").click();
    await until(
      () => page.evaluate(() => [...(CSS.highlights.get("found") ?? [])].map(String)[0] === "peas on Friday"),
      "the words to be marked where they are from",
    );
    // Changing the message keeps what it is about.
    await page.locator(".said").last().hover();
    await page.locator(".said").last().getByRole("button", { name: "Edit" }).click();
    assert.equal(await page.locator(".said.editing .quoted").count(), 1);
    await page.keyboard.type(" And how deep?");
    await page.keyboard.press("Enter");
    await until(async () => (await quotes(w)).length === 2, "the new version to be asked");
    await w.finished();
    assert.equal(await page.locator(".said").last().locator(".quoted").count(), 1);
    assert.deepEqual(w.problems, []);
  });

  it("offers it for words of one message only", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await w.say("First a line about beans.");
    await w.finished();
    await w.say("Then a line about peas.");
    await page.getByText("You said: Then a line about peas.").waitFor();
    await w.finished();
    await mark(page, "about beans", "about peas", "first");
    await page.waitForTimeout(300);
    assert.equal(await button(page).count(), 0, "not over several messages");
    await page.mouse.click(5 + (await page.locator(".conversation").boundingBox()).x, 300);
    // Three clicks mark a whole paragraph, and a bit of what comes after it.
    const at = await place(page, "about beans", "last");
    await page.mouse.click(at.left + 5, at.y, { clickCount: 3 });
    await button(page).click();
    assert.equal(await page.locator(".quoting p").innerText(), "You said: First a line about beans.");
    // One's own words can be quoted too.
    await mark(page, "about beans", "about beans", "first");
    await page.waitForTimeout(100);
    await page.keyboard.press("Control+A");
    await page.waitForTimeout(300);
    assert.equal(await button(page).count(), 0, "not for the whole chat");
    assert.deepEqual(w.problems, []);
  });

  it("keeps the quote for its chat until it is sent or taken away", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await w.say("Water the tomatoes in the morning.");
    await w.finished();
    await mark(page, "in the morning");
    await button(page).click();
    const chat = page.url();
    await page.keyboard.press("Control+Shift+O");
    await page.getByRole("heading", { level: 1 }).waitFor();
    assert.equal(await page.locator(".quoting").count(), 0, "a new chat has none");
    await page.goto(chat);
    await page.reload();
    assert.equal(await page.locator(".quoting p").innerText(), "in the morning");
    // Without words of one's own there is nothing to send.
    assert.equal(await page.getByRole("button", { name: "Send", exact: true }).isDisabled(), true);
    await page.getByRole("button", { name: "Remove the quote" }).click();
    assert.equal(await page.locator(".quoting").count(), 0);
    await until(() => focused(page), "the box to have the focus");
    await w.say("Only this.");
    await w.finished();
    assert.equal((await quotes(w)).length, 0);
    assert.deepEqual(w.problems, []);
  });

  it("doesn't stop a reply when Escape takes the button away", async (t) => {
    const w = await world(t, { model: "slow" });
    const { page } = w;
    await w.say("Tell me about the garden, please.");
    await page.locator(".reply[data-arriving] .markdown").first().waitFor();
    await mark(page, "the garden", "the garden", "first");
    await button(page).waitFor();
    await page.keyboard.press("Escape");
    await until(
      () =>
        button(page)
          .count()
          .then((count) => !count),
      "the button to go",
    );
    await page.waitForTimeout(300);
    assert.equal(await page.locator(".reply[data-arriving]").count(), 1, "the reply goes on");
    await page.keyboard.press("Escape");
    await page.getByText("Stopped.").waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("stands below the words on a phone", async (t) => {
    const w = await world(t, {
      model: "echo",
      page: { viewport: { width: 390, height: 780 }, hasTouch: true, isMobile: true },
    });
    const { page } = w;
    await w.say("Water the tomatoes in the morning, before the sun is high, and never at noon.");
    await w.finished();
    await page.evaluate(() => {
      const node = document.createTreeWalker(
        document.querySelector(".reply .markdown"),
        NodeFilter.SHOW_TEXT,
      );
      const text = node.nextNode();
      getSelection().setBaseAndExtent(text, 10, text, 40);
    });
    await button(page).waitFor();
    await page.waitForTimeout(200);
    await page.screenshot({ path: `${shots}/quote-phone.png` });
    const there = await button(page).boundingBox();
    assert.ok(there.y > (await place(page, "Water the")).y, "below, where the phone's own menu isn't");
    assert.ok(there.x >= 0 && there.x + there.width <= 390 && there.height >= 40);
    await button(page).tap();
    assert.match(await page.locator(".quoting p").innerText(), /tomatoes/);
    assert.deepEqual(w.problems, []);
  });
});
