// Live replies, seen in a real page.
import assert from "node:assert/strict";
import { request } from "node:http";
import { describe, it, test } from "node:test";
import { shots, until, world } from "./world.mjs";

const text = (page) => page.locator(".reply").last().innerText();

describe("live replies", { concurrency: process.env.CI ? 2 : 4 }, () => {
  it("go on while the page is closed, and look the same on two pages", async (t) => {
    const w = await world(t, { model: "slow" });
    await w.say("Tell me something long");
    await until(async () => (await text(w.page)).length > 60, "the beginning of the reply");
    const other = await w.open(`/${new URL(w.page.url()).hash}`);
    const early = await text(w.page);
    const address = w.page.url();
    await w.page.close();
    await new Promise((done) => setTimeout(done, 1200));
    const again = await w.context.newPage();
    await again.goto(address);
    await again.locator(".reply").waitFor();
    const reopened = await text(again);
    assert.ok(reopened.length > early.length, "the reply went on without the page");
    assert.ok(reopened.startsWith(early.slice(0, 50)));
    assert.equal(await again.locator(".reply[data-arriving]").count(), 1, "it is still being written");
    await again.screenshot({ path: `${shots}/m1-reopened.png` });
    await w.finished(again);
    await w.finished(other);
    const [one, two] = await Promise.all([
      again.locator(".column").innerHTML(),
      other.locator(".column").innerHTML(),
    ]);
    const plain = (html) =>
      html.replaceAll(/ (class="word"|tabindex="-?\d+")/g, "").replaceAll(/<\/?span>/g, "");
    assert.equal(plain(one), plain(two));
    assert.match(await text(again), /And a last sentence to end with\./);
    assert.equal((await w.log()).length, 1, "the model was asked once");
    assert.deepEqual(w.problems, []);
  });

  it("let the next message wait, which can be taken back or sent at once", async (t) => {
    const w = await world(t, { model: "slow" });
    const { page } = w;
    const button = (name) => page.getByRole("button", { name, exact: true });
    const box = page.getByRole("textbox", { name: "Message" });
    const waits = page.getByRole("region", { name: "Your next message" });
    await w.say("Tell me something long");
    await button("Stop").waitFor();
    assert.equal(await button("Send").count(), 0, "there is nothing to send yet");
    await box.fill("And shorter");
    await button("Send").click();
    await waits.getByText("And shorter").waitFor();
    await waits.getByText("Goes when the reply is finished").waitFor();
    assert.equal(await box.inputValue(), "");
    await box.fill("In two words");
    await page.keyboard.press("Enter");
    await waits.getByText("In two words").waitFor();
    assert.equal(await waits.locator(".written").innerText(), "And shorter\n\nIn two words");

    // It is the same on every page, also on one that is opened later.
    const other = await w.open(`/${new URL(page.url()).hash}`);
    await other.getByRole("region", { name: "Your next message" }).getByText("And shorter").waitFor();

    await box.fill("Please");
    await button("Back into the message box").click();
    await waits.waitFor({ state: "detached" });
    assert.equal(await box.inputValue(), "And shorter\n\nIn two words\n\nPlease");
    await page.keyboard.press("Enter");
    await waits.waitFor();

    // Stopping starts nothing new.
    await button("Stop").click();
    await waits.getByText("Not sent yet").waitFor();
    assert.equal(await page.locator(".bubble").count(), 1);
    await page.screenshot({ path: `${shots}/ahead.png` });
    await waits.getByRole("button", { name: "Send now" }).click();
    await waits.waitFor({ state: "detached" });
    await other.getByRole("region", { name: "Your next message" }).waitFor({ state: "detached" });
    await page.locator(".bubble").nth(1).getByText("In two words").waitFor();
    await button("Stop").click();
    assert.deepEqual(w.problems, []);
  });

  it("are followed by what was written in the meantime", async (t) => {
    const w = await world(t, { model: "waits" });
    const { page } = w;
    await w.say("Good morning");
    await page.getByRole("button", { name: "Stop", exact: true }).waitFor();
    await page
      .locator("input[type=file]")
      .first()
      .setInputFiles({
        name: "list.txt",
        mimeType: "text/plain",
        buffer: Buffer.from("Milk, bread"),
      });
    await page.getByRole("textbox", { name: "Message" }).fill("What is on my list?");
    await page.keyboard.press("Enter");
    const waits = page.getByRole("region", { name: "Your next message" });
    await waits.getByText("list.txt").waitFor();
    await waits.waitFor({ state: "detached" });
    await page.locator(".sent").getByText("list.txt").waitFor();
    await page.locator(".reply").nth(1).waitFor();
    assert.equal(await page.locator(".bubble").count(), 2);
    await w.finished();
    assert.deepEqual(w.problems, []);
  });

  it("keep what is written and attached while a new chat is still being opened", async (t) => {
    const { page, problems } = await world(t, { model: "echo" });
    await page.route("**/api/chats", async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 900));
      await route.continue();
    });
    const box = page.getByRole("textbox", { name: "Message" });
    await box.fill("Good morning");
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => document.querySelector("textarea")?.value === "");
    const buffer = Buffer.from("Milk, bread");
    await page
      .locator("input[type=file]")
      .first()
      .setInputFiles({ name: "list.txt", mimeType: "text/plain", buffer });
    await box.fill("What is on my list?");
    await page.locator(".bubble").getByText("Good morning").waitFor();
    assert.equal(await box.inputValue(), "What is on my list?");
    await page.locator(".chips").getByText("list.txt").waitFor();
    assert.deepEqual(problems, []);
  });

  it("move with the keys for pages, and so do the settings, without a click first", async (t) => {
    const { page } = await world(t, { model: "steady", chats: [60] });
    const top = (of) => page.locator(of).evaluate((box) => box.scrollTop);
    const still = (of) =>
      page.locator(of).evaluate((box) => box.scrollHeight - box.clientHeight - box.scrollTop);
    await page.locator(".side .chat").first().click();
    await page.locator(".box textarea").focus();
    await until(
      async () => (await top(".conversation")) > 500 && (await still(".conversation")) < 4,
      "its end",
    );
    const end = await top(".conversation");
    await page.keyboard.press("PageUp");
    await until(async () => (await top(".conversation")) < end - 200, "a page up in the chat");
    await page.locator(".box textarea").fill("Two words");
    await page.keyboard.press("End");
    await page.waitForTimeout(300);
    assert.ok((await still(".conversation")) > 100, "in a text, End is for the text");
    await page.setViewportSize({ width: 1280, height: 480 });
    await page.evaluate(() => (location.hash = "#/settings"));
    await page.locator(".settings h1").waitFor();
    await page.keyboard.press("PageDown");
    await until(async () => (await top(".settings")) > 200, "a page down in the settings");
    await page.keyboard.press("End");
    await until(async () => (await still(".settings")) < 4, "the end of the settings");
    await page.keyboard.press("Home");
    await until(async () => (await top(".settings")) < 4, "the beginning of the settings");
    // Also right after a click in the sidebar, which keeps the focus.
    await page.evaluate(() => (location.hash = "#/today"));
    await page.locator(".side").getByRole("button", { name: "Settings" }).click();
    await page.locator(".settings h1").waitFor();
    await page.keyboard.press("PageDown");
    await until(async () => (await top(".settings")) > 200, "a page down after a click in the sidebar");
  });

  it("stay in view until the person scrolls up, by wheel or by key", async (t) => {
    const w = await world(t, { model: "steady" });
    await w.say("Tell me something long");
    const { page } = w;
    const down = page.locator(".down");
    const gap = () =>
      page.locator(".conversation").evaluate((box) => ({
        left: box.scrollHeight - box.clientHeight - box.scrollTop,
        top: box.scrollTop,
      }));
    await until(async () => (await gap()).top > 200, "a reply that is longer than the window");
    assert.equal(await down.getAttribute("data-on"), null);
    const around = await page.locator(".conversation").boundingBox();
    await page.mouse.move(around.x + around.width / 2, around.y + around.height / 2);
    for (const up of [() => page.mouse.wheel(0, -150), () => page.keyboard.press("PageUp")]) {
      await page.locator(".conversation").focus();
      await up();
      await page.locator(".down[data-on]").waitFor();
      await new Promise((done) => setTimeout(done, 500)); // browsers glide too
      const { top } = await gap();
      await new Promise((done) => setTimeout(done, 400));
      assert.ok(Math.abs((await gap()).top - top) < 5, "the view stays where the person put it");
      await down.click();
      await until(async () => (await gap()).left < 60, "the end again");
    }
    assert.deepEqual(w.problems, []);
  });

  it("a long chat opens at its end and stays there while older messages are added above", async (t) => {
    const { page } = await world(t, { model: "echo", chats: [40, 30, 300] });
    await page.locator(".side .chat .open").nth(2).waitFor();
    for (const row of [1, 0, 2]) {
      const seen = await page.evaluate(
        (row) =>
          new Promise((done) => {
            document.querySelectorAll(".side .chat .open")[row].click();
            const start = performance.now();
            const all = [];
            const look = () => {
              const box = document.querySelector(".conversation");
              const replies = box?.querySelectorAll("[data-message]").length;
              const gap = box ? box.scrollHeight - box.clientHeight - box.scrollTop : 0;
              if (replies) all.push({ replies, gap, above: box.scrollTop });
              if (performance.now() - start < 900) requestAnimationFrame(look);
              else done(all);
            };
            requestAnimationFrame(look);
          }),
        row,
      );
      assert.ok(seen.at(-1).replies > seen[0].replies, "older messages were added");
      // They are added until 1600 pixels are ready above, twelve messages at a time.
      assert.ok(seen.at(-1).above < 3200, `more than needed: ${seen.at(-1).above} pixels`);
      const worst = Math.max(...seen.map((one) => one.gap));
      assert.ok(worst < 2, `chat ${row} was ${Math.round(worst)} pixels away from its end`);
    }
  });

  it("end at the model when they are stopped", async (t) => {
    const w = await world(t, { model: "steady" });
    await w.say("Tell me something long");
    await until(async () => (await text(w.page)).length > 40, "the beginning of the reply");
    await w.page.getByRole("button", { name: "Stop", exact: true }).click();
    await w.page.getByText("Stopped.").waitFor();
    const entry = await until(
      async () => (await w.log()).find((one) => one.left_early),
      "the model to be left",
    );
    await new Promise((done) => setTimeout(done, 400));
    const later = (await w.log())[0];
    assert.equal(later.pieces, entry.pieces, "the model writes nothing more");
    await w.page.screenshot({ path: `${shots}/m1-stopped.png` });
  });

  it("show no signs of Markdown when they are stopped or copied", async (t) => {
    const w = await world(t, {
      model: "speaks",
      page: { permissions: ["clipboard-read", "clipboard-write"] },
    });
    const words = Array.from({ length: 400 }, (_, at) => `word${at}`).join(" ");
    await w.orders(`It begins. **${words}** and ends.`);
    await w.say("Tell me something bold");
    await until(async () => (await text(w.page)).includes("word20"), "the bold words");
    await w.page.getByRole("button", { name: "Stop", exact: true }).click();
    await w.page.getByText("Stopped.").waitFor();
    assert.doesNotMatch(await text(w.page), /\*/, "bold words without an end are still bold");
    await w.page.reload();
    await w.page.getByText("Stopped.").waitFor();
    assert.doesNotMatch(await text(w.page), /\*/, "also when the chat is opened again");

    await w.orders("It costs \\$30, not \\$5. In code it stays: `\\$HOME`.");
    await w.page.getByRole("button", { name: "New chat" }).first().click();
    await w.say("What does it cost?");
    await w.finished();
    assert.match(await text(w.page), /It costs \$30, not \$5\./);
    await w.reply().hover();
    await w.reply().getByRole("button", { name: "Copy" }).click();
    const copied = await until(() => w.page.evaluate(() => navigator.clipboard.readText()), "a copy");
    assert.equal(copied.trim(), "It costs $30, not $5. In code it stays: `\\$HOME`.");
  });

  it("say so when they begin again", async (t) => {
    const w = await world(t, { model: "speaks" });
    const round = "The pear tree is not the oldest one in the garden. The oldest is the walnut by the wall. ";
    await w.orders(`${round.repeat(60)}\n---\nThe walnut is the oldest.`);
    await w.say("Which tree is the oldest?");
    await w.finished();
    await w.page.getByText("The model began to repeat itself").waitFor();
    assert.match(await text(w.page), /The walnut is the oldest\./);
    assert.doesNotMatch(await text(w.page), /pear/);
    await w.page.screenshot({ path: `${shots}/m10-began-again.png` });
    assert.deepEqual(w.problems, []);
  });

  it("keep everything that was shown when the engine is killed", async (t) => {
    const w = await world(t, { model: "slow" });
    await w.say("Tell me something long");
    await until(async () => (await text(w.page)).length > 80, "the beginning of the reply");
    const seen = await w.page.locator(".reply .markdown").innerText();
    await w.engine.end("SIGKILL");
    await w.page.getByText("Connecting to L-Ai again…").waitFor();
    await w.engine.start();
    await w.page.getByText("L-Ai was closed while this was being written.").waitFor();
    const after = await w.page.locator(".reply .markdown").innerText();
    const same = (one) => one.replaceAll(/\s+/g, " ").trim();
    assert.ok(same(after).startsWith(same(seen)), `${seen}\n---\n${after}`);
    await w.page.getByText("Connecting to L-Ai again…").waitFor({ state: "detached" });
    await w.page.screenshot({ path: `${shots}/m1-after-kill.png` });
    await w.page.getByRole("button", { name: "Try again" }).click();
    await w.page.getByText("2/2").waitFor();
    await w.finished();
  });

  it("have versions to go between", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    await w.say("The first question");
    await w.finished();
    await page.getByRole("button", { name: "Edit", exact: true }).click();
    await page.getByLabel("Edit your message").fill("A better question");
    await page.keyboard.press("Enter");
    await page.getByText("You said: A better question").waitFor();
    await w.finished();
    await page.getByRole("button", { name: "Try again" }).click();
    await page.locator(".reply .versions").getByText("2/2").waitFor();
    await page.locator(".said").hover();
    await page.screenshot({ path: `${shots}/m1-versions.png` });
    await page.locator(".said").getByRole("button", { name: "Earlier version" }).click();
    await page.getByText("You said: The first question").waitFor();
    await page.locator(".said").getByRole("button", { name: "Later version" }).click();
    await page.getByText("You said: A better question").waitFor();
    assert.equal(await page.locator(".reply .versions").innerText(), "2/2");
    assert.deepEqual(w.problems, []);
  });

  it("stay sensible in a chat far longer than the model's limit", async (t) => {
    const w = await world(t, { model: "small" });
    const filler = "Some more words about the garden and the weather, to fill the space. ".repeat(30);
    for (let number = 1; number <= 12; number++) {
      await w.say(`Remember secret-${number}. ${filler}`);
      await w.page
        .locator(".said")
        .nth(number - 1)
        .waitFor();
      await w.finished();
    }
    await w.say("Which secrets do you know?");
    await w.page.locator(".said").nth(12).waitFor();
    await w.finished();
    const answer = await text(w.page);
    for (let number = 1; number <= 12; number++) assert.ok(answer.includes(`secret-${number}`), answer);
    const notes = w.page.getByText(/Summed up the older part/);
    assert.ok((await notes.count()) > 0, "the page says that it was summed up");
    assert.equal(await w.page.locator(".said").count(), 13, "the chat itself is complete");
    await notes.last().scrollIntoViewIfNeeded();
    await w.page.screenshot({ path: `${shots}/m1-summed-up.png` });
  });

  it("what is typed while a message is on its way stays", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    const box = page.getByLabel("Message", { exact: true });
    let go = () => {};
    const slow = async (route) => {
      if (route.request().method() === "POST") await new Promise((done) => (go = done));
      await route.continue();
    };
    await page.route(/\/api\/chats/, slow);
    for (const [text, next] of [
      ["First", "Typed while the chat is made"],
      ["Second", "Typed while it is sent"],
    ]) {
      await box.fill(text);
      await page.keyboard.press("Enter");
      await page.keyboard.type(next);
      go();
      await page.getByText(`You said: ${text}`).waitFor();
      assert.equal(await box.inputValue(), next);
    }
    await page.unroute(/\/api\/chats/, slow);
    await page.route(/\/api\/chats/, (route) => route.abort());
    await box.fill("Third");
    await page.keyboard.press("Enter");
    await page.getByText("L-Ai isn't answering right now").waitFor();
    assert.equal(await box.inputValue(), "Third", "nothing is lost when sending fails");
  });

  it("are complete when the engine's answer is slower than the reply", async (t) => {
    const w = await world(t, { model: "echo" });
    const { page } = w;
    const slow = async (route) => {
      const response = await route.fetch();
      await new Promise((done) => setTimeout(done, 900));
      await route.fulfill({ response });
    };
    await page.route(/\/api\/chats/, slow);
    await w.say("Hello");
    await page.getByText("You said: Hello").waitFor();
    await w.finished();
    await page.getByRole("button", { name: "Send", exact: true }).waitFor();
    assert.equal(await page.locator(".side .chat [role=img], .side .chat .pulse").count(), 0);
    await w.say("Again");
    await page.getByText("You said: Again").waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("say what went wrong", async (t) => {
    const said = {
      "wrong-key": /didn't accept the key/,
      "no-credit": /no credit left/,
      "rate-limit": /Try again in 7 seconds/,
      overloaded: /overloaded right now/,
      "cut-off": /connection broke/,
      "error-inside": /went wrong|ran out of memory/,
      "broken-json": /can't be read/,
      empty: /can't be read/,
      "too-short": /too long for this model/,
    };
    const w = await world(t, { model: "echo" });
    for (const [model, words] of Object.entries(said)) {
      const chat = await w.page.evaluate(async (name) => {
        const body = JSON.stringify({ model: `test/${name}`, text: "Hello", key: name });
        const answer = await fetch("/api/chats", { method: "POST", body });
        return (await answer.json()).chat.id;
      }, model);
      await w.page.evaluate((id) => (location.hash = `#/chat/${id}`), chat);
      await w.page.locator(".trouble, .aside").getByText(words).first().waitFor();
      await w.page.waitForTimeout(250);
      await w.page.screenshot({ path: `${shots}/problem-${model}.png` });
    }
  });
});

test("requests that don't come from the page are refused", async (t) => {
  const w = await world(t, { model: "echo" });
  const { port } = w.engine;
  const cookies = await w.context.cookies();
  const own = {
    Host: `127.0.0.1:${port}`,
    Cookie: cookies.map(({ name, value }) => `${name}=${value}`).join("; "),
  };
  const ask = (headers, method = "GET", path = "/api/state") =>
    new Promise((done, failed) => {
      const sent = request(
        { host: "127.0.0.1", port, path, method, headers: { ...own, ...headers } },
        (answer) => {
          answer.resume();
          done(answer.statusCode);
        },
      );
      sent.on("error", failed);
      sent.end(method === "POST" ? "{}" : undefined);
    });
  assert.equal(await ask({}), 200);
  assert.equal(await ask({ Cookie: "" }), 403);
  assert.equal(await ask({ Cookie: own.Cookie.replace(/=.*/, "=guess") }), 403);
  assert.equal(await ask({ Host: "localhost" }), 403);
  assert.equal(await ask({ Host: `evil.example:${port}` }), 403);
  assert.equal(await ask({ Origin: "http://evil.example" }), 403);
  assert.equal(await ask({}, "POST", "/api/chats"), 403, "a change without an origin");
  assert.equal(await ask({ Origin: `http://127.0.0.1:${port}` }, "POST", "/api/chats"), 201);

  // The same from a real page of somebody else, in a browser that has the cookie.
  const { createServer } = await import("node:http");
  const evil = createServer((_, answer) =>
    answer.setHeader("content-type", "text/html").end("<p>Another page"),
  );
  await new Promise((done) => evil.listen(0, "127.0.0.1", done));
  t.after(() => evil.close());
  const page = await w.context.newPage();
  await page.goto(`http://127.0.0.1:${evil.address().port}/`);
  const statuses = [];
  page.on("response", (answer) => answer.url().includes(`:${port}/`) && statuses.push(answer.status()));
  await page.evaluate(async (address) => {
    for (const method of ["GET", "POST"])
      await fetch(`${address}/api/chats`, { method, mode: "no-cors", credentials: "include" }).catch(
        () => {},
      );
    const frame = document.createElement("iframe");
    frame.src = `${address}/`;
    document.body.append(frame);
    await new Promise((done) => setTimeout(done, 500));
  }, w.engine.address);
  assert.ok(statuses.length > 0 && statuses.every((status) => status === 403), String(statuses));
  const { chats } = await (await w.page.request.get(`${w.engine.address}/api/state`)).json();
  assert.equal(chats.length, 1, "only the chat that the own page made");
});
