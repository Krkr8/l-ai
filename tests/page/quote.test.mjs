// Answering to passages: marking one brings a button and a field for a comment, and all of them go along with the next
// message.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { shots, until, world } from "./world.mjs";

const box = (page) => page.getByLabel("Message", { exact: true });
const button = (page) => page.locator(".reply-to");
const about = (page) => page.getByLabel("What about this passage?");
const passages = (page) => page.locator(".quoting q").allInnerTexts();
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
  const box = await page.locator(".conversation").boundingBox();
  const seen = await place(page, from, which);
  if (seen.y < box.y + 60 || seen.y < 60) {
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.wheel(0, seen.y - 300);
    await page.waitForTimeout(300);
  }
  const [start, end] = [await place(page, from, which), await place(page, to, which)];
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
    await until(
      () => about(page).evaluate((one) => one === document.activeElement),
      "the field for a comment",
    );
    assert.deepEqual(await passages(page), ["peas on Friday"], "in the message already");
    assert.equal(await button(page).count(), 0);
    await page.keyboard.press("Enter"); // without a comment
    await until(() => focused(page), "the box to have the focus");
    assert.equal(await page.locator(".about-quote").count(), 0);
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
      /this passage of your earlier reply\. .*\]\\n<quote>\\npeas on Friday\\n<\/quote>/,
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

  it("takes several passages, each with a comment, and text of one's own", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await w.say("The beans go in on Monday, the peas on Friday, and the roses in autumn.");
    await w.finished();
    await mark(page, "beans go in on Monday");
    await button(page).click();
    await page.keyboard.type("Is that not too early?");
    await page.waitForTimeout(200);
    await page.screenshot({ path: `${shots}/quote-comment.png` });
    const [card, words] = [
      await page.locator(".about-quote").boundingBox(),
      await place(page, "beans go in on Monday"),
    ];
    assert.ok(card.y + card.height <= words.y, "the field doesn't cover the words");
    await page.keyboard.press("Enter");
    await mark(page, "peas on Friday");
    await button(page).click();
    // A click beside the field keeps what was typed.
    await page.keyboard.type("How deep");
    await mark(page, "roses in autumn");
    await button(page).click();
    await page.keyboard.press("Escape");
    assert.equal(await page.locator(".reply").count(), 1);
    assert.deepEqual(await passages(page), ["beans go in on Monday", "peas on Friday", "roses in autumn"]);
    // A comment can be changed later, right in the box.
    await page.locator(".quoting").getByText("How deep").click();
    await page.waitForTimeout(200);
    await page.screenshot({ path: `${shots}/quote-change.png` });
    await page.keyboard.type(" exactly?");
    await page.keyboard.press("Enter");
    await until(() => focused(page), "the box to have the focus");
    await page.keyboard.type("Thank you for the plan!");
    await page.waitForTimeout(200);
    await page.screenshot({ path: `${shots}/quote-several.png` });
    await page.keyboard.press("Enter");
    await until(async () => (await quotes(w)).length === 1, "the message to be sent");
    await w.finished();
    const sent = (await quotes(w))[0];
    const order = [
      "passage 1 of 3",
      "Is that not too early?",
      "peas on Friday",
      "How deep exactly?",
      "passage 3 of 3",
      "Thank you",
    ];
    const places = order.map((one) => sent.lastIndexOf(one));
    assert.ok(!places.includes(-1) && places.every((one, index) => !index || one > places[index - 1]), sent);
    const said = page.locator(".said").last();
    assert.equal(await said.locator(".quoted").count(), 3);
    assert.deepEqual(await said.locator(".bubble").allInnerTexts(), [
      "Is that not too early?",
      "How deep exactly?",
      "Thank you for the plan!",
    ]);
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${shots}/quote-several-sent.png` });
    // Each text can be changed for itself.
    await said.hover();
    await said.getByRole("button", { name: "Edit" }).click();
    const fields = page.locator(".said.editing textarea");
    assert.equal(await fields.count(), 3);
    await fields.first().fill("Really on Monday?");
    await page.screenshot({ path: `${shots}/quote-edit.png` });
    await page.keyboard.press("Enter");
    await until(async () => (await quotes(w)).length === 2, "the new version to be asked");
    await w.finished();
    assert.equal(
      await page.locator(".said").last().locator(".bubble").first().innerText(),
      "Really on Monday?",
    );
    // A comment alone is a message too.
    await mark(page, "roses in autumn", "roses in autumn", "first");
    await button(page).click();
    await page.keyboard.type("Which ones?");
    await page.keyboard.press("Enter");
    await until(() => focused(page), "the box to have the focus");
    await page.keyboard.press("Enter");
    await until(async () => (await quotes(w)).length === 3, "the comment to be sent");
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
    assert.deepEqual(await passages(page), ["You said: First a line about beans."]);
    await page.keyboard.press("Escape");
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
    await page.keyboard.press("Escape");
    const chat = page.url();
    await page.keyboard.press("Control+Shift+O");
    await page.getByRole("heading", { level: 1 }).waitFor();
    assert.equal(await page.locator(".quoting").count(), 0, "a new chat has none");
    await page.goto(chat);
    await page.reload();
    assert.deepEqual(await passages(page), ["in the morning"]);
    // Without words of one's own there is nothing to send.
    assert.equal(await page.getByRole("button", { name: "Send", exact: true }).isDisabled(), true);
    await page.getByRole("button", { name: "Remove this passage" }).click();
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
    assert.match((await passages(page))[0], /tomatoes/);
    const field = await page.locator(".about-quote").boundingBox();
    assert.ok(field.x >= 0 && field.x + field.width <= 390, "all of the field can be seen");
    await about(page).fill("Every day?");
    await page.waitForTimeout(200);
    await page.screenshot({ path: `${shots}/quote-phone-field.png` });
    await page.getByRole("button", { name: "Add to the message" }).tap();
    await page.locator(".quoting").getByText("Every day?").waitFor();
    assert.deepEqual(w.problems, []);
  });
});
