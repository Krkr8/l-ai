// L-Ai on the person's other devices: opening it, the iPhone, and a laptop that is a window to this computer.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { ADDRESS, HOST, iphone, tailnet } from "./net.mjs";
import { shots, until, world } from "./world.mjs";

const button = (where, name) => where.getByRole("button", { name, exact: true });
const to = (page, hash) => page.evaluate((value) => (location.hash = value), hash);
const message = (page) => page.getByLabel("Message", { exact: true });
const ask = (page, path, method = "GET", body = undefined) =>
  page.evaluate(
    ([path, method, body]) =>
      fetch(`/api${path}`, { method, body: body && JSON.stringify(body) }).then(async (answer) => ({
        status: answer.status,
        data: await answer.json().catch(() => null),
      })),
    [path, method, body],
  );

/** An L-Ai that is open to the other devices already. */
async function opened(t, plan = {}, network = {}) {
  const net = await tailnet(t, network);
  const w = await world(t, { model: "echo", ...plan, env: net.env });
  await ask(w.page, "/remote", "POST", { do: "on" });
  await until(async () => (await ask(w.page, "/state")).data.remote.state === "on", "the way in");
  return { w, net };
}

/** An iPhone with that L-Ai open. */
async function phoned(t, plan, more) {
  const { w, net } = await opened(t, plan);
  const phone = await iphone(t, net, { watch: w.watch, ...more });
  await message(phone.page).waitFor();
  return { w, net, ...phone };
}

/** One section of each page of the settings */
const SETTINGS = ["look", "assistant", "models", "connectors", "chats", "devices", "about"];

describe("other devices", { concurrency: process.env.CI ? 2 : 6 }, () => {
  it("is opened step by step, and closed again", async (t) => {
    const net = await tailnet(t, { state: "NeedsLogin", allowed: false, wait: 1.5 });
    const w = await world(t, { env: net.env });
    const { page, engine } = w;
    await to(page, "#/settings/devices");
    const part = page.locator("#devices");
    await button(part, "Sign in to Tailscale").click();
    await part.getByText("Tailscale wants a yes from you in your browser").waitFor();
    await page.screenshot({ path: `${shots}/m8-steps.png` });
    await part.getByText("Signed in to Tailscale as kim@example.com").waitFor();
    assert.deepEqual(engine.opened, ["https://login.tailscale.com/a/123abc"]);
    await part.getByText("Only devices that are signed in as kim@example.com get in.").waitFor();
    await button(part, "Turn on").click();
    await part.getByRole("link", { name: /login\.tailscale\.com\/f\/serve/ }).waitFor();
    await part.getByText(ADDRESS, { exact: true }).waitFor({ timeout: 100_000 });
    await part.getByRole("img", { name: "Code for the camera of your phone" }).waitFor();
    await part.getByText("Your other devices: iphone, old-laptop.").waitFor();
    await page.screenshot({ path: `${shots}/m8-open.png` });
    assert.equal(Object.keys(net.read().serve.Web).length, 1);
    await button(part, "Turn off").click();
    await button(part, "Turn on").waitFor();
    await until(() => !Object.keys(net.read().serve.Web).length, "Tailscale to lead nowhere");
    assert.deepEqual(w.problems, []);
  });

  it("says what stands in the way, and how to go on", async (t) => {
    const net = await tailnet(t, { state: "Stopped", denied: true });
    const w = await world(t, { env: net.env });
    const { page } = w;
    await to(page, "#/settings/devices");
    const part = page.locator("#devices");
    await button(part, "Connect").click();
    await part.getByText("sudo tailscale set --operator=$USER").waitFor();
    await page.screenshot({ path: `${shots}/m8-operator.png` });
    net.set({ denied: false });
    await button(part, "Try again").click();
    await button(part, "Turn on").waitFor();
    // Other things that Tailscale may say, seen without a click because L-Ai keeps looking.
    net.set({ state: "NeedsMachineAuth" });
    await part.getByText("has to be approved").waitFor();
    net.set({ state: "Running", tags: ["tag:things"] });
    await part.getByText("has a tag in Tailscale").waitFor();
    assert.deepEqual(w.problems, []);
  });

  it("works on an iPhone: chatting, switching, search, and nothing that zooms or sticks out", async (t) => {
    const { w, page } = await phoned(t, { model: "echo", chats: [8, 4, 2] });
    await w.say("Hello from the sofa", page);
    await w.finished(page);
    assert.match(await w.reply(page).innerText(), /Hello from the sofa/);
    await page.screenshot({ path: `${shots}/m8-phone-chat.png` });
    // The computer shows the same chat.
    await w.page
      .getByRole("navigation")
      .getByRole("button", { name: /Hello from the sofa/ })
      .first()
      .waitFor();
    await button(page, "Show chats").click();
    const side = page.getByRole("navigation", { name: "Chats" });
    await side.getByRole("button", { name: "How tides work", exact: true }).click();
    await page.getByText("The Moon pulls on the oceans").first().waitFor();
    await button(page, "Show chats").click();
    await page.waitForTimeout(350);
    await page.screenshot({ path: `${shots}/m8-phone-chats.png` });
    await side.getByRole("button", { name: "Search" }).click();
    await page.getByRole("dialog").getByRole("combobox").fill("ferns");
    await page.getByRole("option").filter({ hasText: "Ferns" }).first().click();
    await page.getByText("Ferns, hostas and ivy").first().waitFor();
    // Letters below 16 px make an iPhone zoom in as soon as somebody types.
    for (const hash of ["#/", ...SETTINGS.map((part) => `#/settings/${part}`), "#/main", "#/activity"]) {
      await to(page, hash);
      await page.waitForTimeout(250);
      const found = await page.evaluate(() => ({
        small: [
          ...document.querySelectorAll(
            "input:not([type=radio],[type=checkbox],[type=file]), textarea, select",
          ),
        ]
          .filter((one) => Number.parseFloat(getComputedStyle(one).fontSize) < 16)
          .map((one) => one.outerHTML.slice(0, 120)),
        wide: document.scrollingElement.scrollWidth - innerWidth,
      }));
      assert.deepEqual(found, { small: [], wide: 0 }, hash);
    }
    assert.deepEqual(w.problems, []);
  });

  it("stays above the keyboard, and the chats can be pushed away", async (t) => {
    const { w, page } = await phoned(t, { model: "echo", chats: [8] });
    await page.evaluate(() => {
      // No test browser has the keyboard of an iPhone, which hides a part of the page and tells nobody but this.
      const height = innerHeight - 336;
      Object.defineProperty(visualViewport, "height", { get: () => height });
      // An iPhone says that the whole window is that small too, just then.
      Object.defineProperty(window, "innerHeight", { get: () => height, configurable: true });
      visualViewport.dispatchEvent(new Event("resize"));
    });
    const bottom = async (what) => {
      const box = await what.boundingBox();
      return box.y + box.height;
    };
    await page.waitForTimeout(500);
    const height = page.viewportSize().height - 336;
    const lowest = await bottom(page.locator(".bottom"));
    assert.ok(lowest <= height + 1, `the message box ends at ${lowest}, the keyboard begins at ${height}`);
    await page.screenshot({
      path: `${shots}/m8-phone-keyboard.png`,
      clip: { x: 0, y: 0, width: 390, height },
    });
    await button(page, "Show chats").click();
    const side = page.locator("nav.side");
    await page.waitForTimeout(350);
    const push = (from, way) =>
      side.evaluate(
        async (element, [from, way]) => {
          const at = (kind, x) =>
            element.dispatchEvent(
              Object.assign(new Event(kind, { bubbles: true }), { touches: [{ clientX: x, clientY: 300 }] }),
            );
          at("touchstart", from);
          for (let step = 1; step <= 8; step++) {
            at("touchmove", from + (way * step) / 8);
            await new Promise(requestAnimationFrame);
          }
          await new Promise((done) => setTimeout(done, 400)); // slowly, so that only the distance counts
          at("touchend", from + way);
        },
        [from, way],
      );
    await push(250, -60);
    await page.waitForTimeout(350);
    assert.equal((await side.boundingBox()).x, 0, "a little push does nothing");
    await push(250, -180);
    await page.waitForTimeout(350);
    assert.ok((await side.boundingBox()).x < -200, "a big one closes it");
    assert.deepEqual(w.problems, []);
  });

  it("goes up and down with the keyboard, which goes when somebody scrolls", (t) => withKeyboard(t));

  it("does so on a slow phone too", (t) => withKeyboard(t, 300));

  /** [late]: how many milliseconds the phone takes until it draws the first picture of a movement. */
  async function withKeyboard(t, late = 0) {
    const { w, page } = await phoned(t, { model: "echo", chats: [8, 4, 2] });
    await page.evaluate((wait) => {
      const page = document.documentElement;
      const busy = () => {
        for (const from = performance.now(); "moving" in page.dataset && performance.now() - from < wait; );
      };
      new MutationObserver(busy).observe(page, { attributeFilter: ["data-moving"] });
    }, late);
    await button(page, "Show chats").click();
    await page.locator("nav.side").getByRole("button", { name: "How tides work", exact: true }).click();
    await page.getByText("The Moon pulls on the oceans").first().waitFor();
    await page.waitForTimeout(500);
    await page.evaluate(() => {
      const whole = visualViewport.height;
      let seen = whole;
      Object.defineProperty(visualViewport, "height", { get: () => seen });
      window.keyboard = (there) => {
        seen = there ? whole - 336 : whole;
        visualViewport.dispatchEvent(new Event("resize"));
      };
      // An iPhone brings it for a field that a finger chose, and takes it away with the cursor.
      document.addEventListener(
        "focusin",
        (event) => event.target.matches("textarea") && window.keyboard(true),
      );
      const LATE = 450; // milliseconds, as there
      document.addEventListener("focusout", () => {
        window.told = performance.now() + LATE;
        setTimeout(() => window.keyboard(false), LATE);
      });
      const focus = HTMLElement.prototype.focus;
      HTMLElement.prototype.focus = function (how) {
        window.how = how;
        focus.call(this, how);
      };
      window.film = async () => {
        const frames = [];
        const from = performance.now();
        const [bottom, talk] = [".bottom", ".conversation"].map((one) => document.querySelector(one));
        const look = () => {
          const left = talk.scrollHeight - talk.clientHeight - talk.scrollTop;
          const early = window.told - performance.now(); // how long before the iPhone says that the keyboard goes
          frames.push([Math.round(bottom.getBoundingClientRect().bottom), Math.round(left), early]);
        };
        const moves = () => new Set(frames.slice(-5).map(([place]) => place)).size > 1;
        while (performance.now() - from < 700 || moves()) {
          await new Promise(requestAnimationFrame);
          // Such a watcher is told when everything has its place in this frame, after the page's own. A moment later,
          // a slow computer may be on its way to the next frame, and says where things are that nobody ever sees.
          await new Promise((done) => {
            const watcher = new ResizeObserver(() => {
              look();
              watcher.disconnect();
              done();
            });
            watcher.observe(document.body);
          });
        }
        return frames;
      };
      window.drag = async (what, way) => {
        const at = (kind, y) =>
          what.dispatchEvent(
            Object.assign(new Event(kind, { bubbles: true }), { touches: [{ clientX: 200, clientY: y }] }),
          );
        at("touchstart", 300);
        for (let step = 1; step <= 5; step++) at("touchmove", 300 + (way * step) / 5);
        at("touchend", 300 + way);
      };
    });
    const height = page.viewportSize().height;
    const box = message(page);
    const between = (frames, from, to) => {
      const places = frames.map(([bottom]) => bottom);
      const way = Math.sign(to - from);
      assert.ok(Math.abs(places.at(-1) - to) <= 1, `it ends at ${places.at(-1)}, not at ${to}`);
      // A jump has two places. A slow computer draws only a few of those on the way.
      assert.ok(new Set(places).size > 3, `it moves instead of jumping: ${places}`);
      for (const [index, place] of places.entries())
        assert.ok(!index || (place - places[index - 1]) * way >= -1, `only one way: ${places}`);
      assert.ok(
        frames.every(([, left]) => left <= 1),
        `the end of the talk stays above the box: ${frames.map(([bottom, left]) => `${bottom}/${left}`)}`,
      );
    };
    let film = page.evaluate(() => window.film());
    await box.tap();
    between(await film, height, height - 336);
    assert.deepEqual(await page.evaluate(() => window.how), { preventScroll: true }, "iOS pushes nothing");
    await box.fill("Half a thought");
    const has = () => box.evaluate((one) => one === document.activeElement);
    await box.evaluate((one) => window.drag(one, -80));
    assert.equal(await has(), true, "scrolling in the text itself");
    await page.locator(".conversation").evaluate((one) => window.drag(one, 6));
    assert.equal(await has(), true, "a finger that only shakes");
    film = page.evaluate(() => window.film());
    await page.locator(".conversation").evaluate((one) => window.drag(one, 60));
    assert.equal(await has(), false);
    film = await film;
    between(film, height - 336, height);
    const [, , early] = film.find(([bottom]) => bottom > height - 330);
    if (!late) assert.ok(early > 100, `it doesn't wait for the iPhone to say so: ${early} ms before`);
    assert.equal(await box.inputValue(), "Half a thought");
    assert.deepEqual(w.problems, []);
  }

  it("takes files and answers cards from the iPhone", async (t) => {
    const { w, page } = await phoned(t, { model: "doer", connectors: { Tasks: "tasks" } });
    await page
      .locator("input[type=file]")
      .setInputFiles([
        { name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("The boat is called Pelican.") },
      ]);
    await page.getByText("notes.txt").waitFor();
    await w.say("What is in it?", page);
    await w.finished(page);
    await w.say('call tasks_create_task {"title": "Buy milk"}', page);
    const card = page.locator("section.action").last();
    await card.getByText("Do this in Tasks?").waitFor();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${shots}/m8-phone-card.png` });
    await card.getByRole("button", { name: "Do it" }).click();
    await card.getByText("Done in Tasks").waitFor();
    await w.say('call tasks_create_task {"title": "Buy a goat"}', page);
    await card.getByText("Buy a goat").waitFor();
    await card.getByRole("button", { name: "No", exact: true }).click();
    await w.finished(page);
    const { calls } = await w.connectors.log();
    const made = calls.filter((one) => one.tool === "create_task").map((one) => one.values.title);
    assert.deepEqual(made, ["Buy milk"]);
    assert.deepEqual(w.problems, []);
  });

  it("keeps a reply while the iPhone is locked", async (t) => {
    const { w, net, page, context } = await phoned(t, { model: "steady" });
    await w.say("Tell me a long story", page);
    await w.reply(page).getByText(/\w+/).first().waitFor();
    const before = (await w.reply(page).innerText()).length;
    // Locked: the connection is gone, and nothing comes back until somebody wakes it.
    await context.setOffline(true);
    net.asleep = true;
    net.cut();
    const writing = async () => (await ask(w.page, "/state")).data.chats[0].writing;
    await until(async () => !(await writing()), "the end of the reply", 30);
    assert.ok((await w.reply(page).innerText()).length < 2 * before + 2000);
    net.asleep = false;
    await context.setOffline(false);
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await w.finished(page);
    const whole = (await ask(w.page, `/chats/${(await ask(w.page, "/state")).data.chats[0].id}`)).data;
    const said = whole.messages.at(-1).parts.at(-1).text;
    assert.equal(whole.messages.at(-1).state, "done");
    const simple = (text) => text.replace(/\W+/g, "");
    assert.ok(simple(await w.reply(page).innerText()).endsWith(simple(said.slice(-200))), "all of it");
    assert.deepEqual(
      w.problems.filter((one) => !/EventSource|network|access control/i.test(one)),
      [],
    );
  });

  it("leaves what belongs to the computer at the computer", async (t) => {
    const { w, page } = await phoned(t, { model: "echo", connectors: { Tasks: "tasks" } });
    for (const part of SETTINGS) {
      await to(page, `#/settings/${part}`);
      await page.locator(`#${part}`).waitFor();
      for (const name of ["Add a model", "Add a connector", "Quit L-Ai", "Turn off", "Change"])
        assert.equal(await button(page, name).count(), 0, `${name}, ${part}`);
    }
    await to(page, "#/settings/devices");
    await page.getByText("You are using the L-Ai on kim-pc.").waitFor();
    await page.screenshot({ path: `${shots}/m8-phone-settings.png`, fullPage: true });
    await to(page, "#/settings/models");
    const [source] = (await ask(page, "/state")).data.sources;
    await button(page, `More for ${source.name}`).click();
    await page.getByRole("menuitem", { name: "Choose models" }).waitFor();
    assert.equal(await page.getByRole("menuitem", { name: "Remove" }).count(), 0);
    await page.keyboard.press("Escape");
    assert.equal((await ask(page, `/sources/${source.id}`, "DELETE")).status, 403);
    await to(page, `#/connector/${w.connectors.ids.Tasks}`);
    await page.getByText("Create task").waitFor();
    assert.equal(await page.getByRole("switch", { name: "Create task" }).count(), 0);
    // And the engine doesn't only hide it.
    for (const [path, body] of [
      ["/remote", { do: "off" }],
      ["/desktop", { do: "quit" }],
      ["/connectors", { address: "https://example.org/mcp", name: "More" }],
      ["/window", { to: ADDRESS }],
    ])
      assert.deepEqual(
        await ask(page, path, "POST", body),
        { status: 403, data: { problem: "only_there" } },
        path,
      );
    assert.deepEqual(w.problems, []);
  });

  it("lets nobody else in", async (t) => {
    const { w, net } = await opened(t);
    net.user = "robin@example.com";
    const robin = await iphone(t, net);
    assert.doesNotMatch(await robin.page.content(), /id="root"/);
    assert.equal((await robin.page.goto(`${ADDRESS}/api/state`)).status(), 403);
    // Straight to the port, with a name that somebody made up
    const { address } = w.engine;
    for (const path of ["/", "/api/state", "/from/guess/api/state"]) {
      const answer = await fetch(address + path, {
        headers: { "Tailscale-User-Login": "kim@example.com", "X-Forwarded-Host": HOST },
      });
      assert.equal(answer.status, 403, path);
    }
  });

  it("says clearly that the computer is away, and comes back by itself", async (t) => {
    const { w, net, page } = await phoned(t);
    await w.say("Hello", page);
    await w.finished(page);
    const kept = await page.evaluate(() =>
      navigator.serviceWorker
        ? Promise.race([
            navigator.serviceWorker.ready.then(() => true),
            new Promise((done) => setTimeout(() => done(false), 4000)),
          ])
        : false,
    );
    net.asleep = true;
    net.cut();
    await page.getByText("kim-pc can't be reached right now").waitFor({ timeout: 25_000 });
    await page.screenshot({ path: `${shots}/m8-phone-away.png` });
    if (kept) {
      await page.reload({ waitUntil: "commit" }).catch(() => {});
      await page
        .getByRole("heading", { name: "Your computer can't be reached" })
        .waitFor({ timeout: 15_000 });
      await page.waitForTimeout(200);
      await page.screenshot({ path: `${shots}/m8-phone-away-page.png` });
    } else t.diagnostic("this browser has no service worker with a made-up certificate");
    net.asleep = false;
    await message(page).waitFor({ timeout: 20_000 });
    await page.getByText("kim-pc can't be reached").waitFor({ state: "detached", timeout: 20_000 });
  });
});

describe("a laptop as a window", { concurrency: process.env.CI ? 1 : 2 }, () => {
  it("shows the L-Ai on the other computer from the first start, and goes back to its own", async (t) => {
    const { w: pc, net } = await opened(t, { chats: [2, 2], model: "echo" });
    // The laptop is another computer in the same network.
    const own = await tailnet(t, { name: "old-laptop", peers: ["kim-pc"] });
    const laptop = await world(t, {
      fresh: true,
      env: { ...own.env, L_AI_WINDOW_WAY: net.way },
    });
    const { page, engine } = laptop;
    engine.say({ shell: { tray: true } });
    await button(page, "Use the L-Ai on my other computer").click();
    await page.getByRole("button", { name: /kim-pc/ }).waitFor();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${shots}/m8-laptop-first.png` });
    await page.getByRole("button", { name: /kim-pc/ }).click();
    await message(page).waitFor();
    await page.getByRole("navigation").getByRole("button", { name: "How tides work", exact: true }).click();
    await page.getByText("The Moon pulls on the oceans").first().waitFor();
    await laptop.say("Hello from the train");
    await laptop.finished();
    await page.screenshot({ path: `${shots}/m8-laptop.png` });
    await pc.page
      .getByRole("navigation")
      .getByRole("button", { name: /Hello from the train|How tides/ })
      .first()
      .waitFor();
    // Its own desktop stays its own.
    await to(page, "#/settings/devices");
    await page.getByText("This is a window to the L-Ai on kim-pc.").waitFor();
    await to(page, "#/settings/desktop");
    await page.getByRole("switch", { name: "Start with the computer" }).click();
    await until(() => engine.desktop.start, "the laptop to start with the computer");
    await page.getByRole("switch", { name: "Start with the computer", checked: true }).waitFor();
    assert.equal(pc.engine.desktop.start, false);
    await page.screenshot({ path: `${shots}/m8-laptop-settings.png` });
    // The other computer goes to sleep.
    await to(page, "#/");
    await pc.engine.end();
    await page.getByText("kim-pc can't be reached right now").waitFor({ timeout: 20_000 });
    await button(page, "Pause AI").click();
    await page.getByText("L-Ai isn't answering right now.").waitFor();
    // It doesn't begin to wait anew on another page.
    await to(page, "#/settings/devices");
    await page.getByRole("heading", { name: "Settings" }).waitFor();
    await to(page, "#/");
    await page.getByText("kim-pc can't be reached right now").waitFor({ timeout: 1000 });
    await page.reload();
    await page.getByRole("heading", { name: "Your computer can't be reached" }).waitFor();
    await page.screenshot({ path: `${shots}/m8-laptop-away.png` });
    await pc.engine.start();
    await message(page).waitFor({ timeout: 20_000 });
    await to(page, "#/settings/devices");
    await button(page, "Use this computer's own L-Ai").click();
    await page.getByRole("heading", { name: "What should your assistant be called?" }).waitFor();
  });
});
