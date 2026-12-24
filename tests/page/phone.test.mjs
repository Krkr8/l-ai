// L-Ai on a phone over its own way: the page from the web, the real program in it, and a computer behind a relay.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";
import { link, ownRelay, phoneSite, withoutPhone } from "./link.mjs";
import { problems } from "./looks.mjs";
import { shots, world } from "./world.mjs";

const PHONE = {
  viewport: { width: 390, height: 844 },
  deviceScaleFactor: 2,
  hasTouch: true,
  isMobile: true,
  userAgent:
    "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1",
  ...(process.env.L_AI_LANGUAGE === "ar" ? { locale: "ar-IQ" } : {}),
};
const button = (where, name) => where.getByRole("button", { name, exact: true });

/** At the computer itself, as its page does it. */
const at = (pc, method, path, values) =>
  pc.page.evaluate(
    ([method, path, values]) =>
      fetch(`/api${path}`, { method, ...(values ? { body: JSON.stringify(values) } : {}) }).then((one) =>
        one.json(),
      ),
    [method, path, values],
  );

describe("on a phone, over L-Ai's own way", { skip: withoutPhone }, () => {
  it("connects with a code, chats, comes back, and is removed", async (t) => {
    const [relay, site] = await Promise.all([ownRelay(t), phoneSite(t)]);
    const pc = await world(t, { model: "echo", chats: [2, 2], env: { L_AI_LINK: link } });
    await at(pc, "POST", "/link", { do: "relay", relay });
    const earlier = (await at(pc, "POST", "/link", { do: "code" })).code;
    const context = await pc.browser.newContext(PHONE);
    const phone = await context.newPage();
    const wrong = [];
    phone.on("pageerror", (error) => wrong.push(error.message));
    const picture = async (name) => {
      await phone.waitForTimeout(300);
      await phone.screenshot({ path: `${shots}/phone-${name}.png` });
      assert.deepEqual(await problems(phone), [], name);
    };

    // Without a code it says what to do.
    await phone.goto(site);
    await phone.getByRole("heading", { name: "Connect to your computer" }).waitFor();
    await phone.getByLabel("Code").fill("hello");
    await button(phone, "Connect").click();
    await phone.getByText("This isn't a code of L-Ai.").waitFor();
    await picture("paste");

    // A code that nobody used, and then a new one in the same tab: only the new one counts.
    await phone.goto(`${site}#${earlier}`);
    await phone.getByRole("heading", { name: "Put L-Ai on your Home Screen" }).waitFor();
    const { code } = await at(pc, "POST", "/link", { do: "code" });
    await phone.goto(`${site}#${code}`);
    await phone.getByRole("heading", { name: "Put L-Ai on your Home Screen" }).waitFor();
    await picture("keep");
    const began = Date.now();
    await button(phone, "Use it here in Safari").click();
    await phone.getByLabel("Message", { exact: true }).waitFor();
    t.diagnostic(`paired and open after ${Date.now() - began} ms`);
    assert.equal(new URL(phone.url()).hash.includes(code), false, "the code isn't in the address any more");
    const { devices } = await at(pc, "GET", "/state");
    assert.deepEqual(
      devices.all.map((one) => one.name),
      ["iPhone"],
    );

    await phone.getByLabel("Message", { exact: true }).fill("Hello from the bus, مرحبًا");
    await button(phone, "Send").click();
    await phone.locator(".reply:last-child", { hasText: "Hello from the bus, مرحبًا" }).waitFor();
    await phone.locator(".reply:last-child:not([data-arriving])").waitFor();
    await phone.waitForTimeout(400);
    await phone.screenshot({ path: `${shots}/phone-chat.png` });

    // What happens at the computer is seen on the phone at once.
    await at(pc, "PATCH", "/settings", { style: "petrol", mode: "dark" });
    await phone.locator("html[data-style=petrol][data-mode=dark]").waitFor({ timeout: 3000 });
    await phone.waitForTimeout(600);

    // Opened again: no question, and the colours are there from the start.
    const again = Date.now();
    await phone.reload();
    await phone.getByLabel("Message", { exact: true }).waitFor();
    t.diagnostic(`open again after ${Date.now() - again} ms`);
    await phone.locator(".reply", { hasText: "Hello from the bus" }).waitFor();

    // The Home Screen opens the address with the used code each time.
    await phone.goto("about:blank");
    await phone.goto(`${site}#${code}`);
    await phone.getByLabel("Message", { exact: true }).waitFor();

    // The program on the computer falls over, without a word: both find each other again.
    const { pid } = pc.engine.process;
    const children = readFileSync(`/proc/${pid}/task/${pid}/children`, "utf8").trim().split(" ");
    const way = children.find((one) => readFileSync(`/proc/${one}/cmdline`, "utf8").includes("l-ai-link"));
    const broken = Date.now();
    process.kill(Number(way), "SIGKILL");
    await at(pc, "PATCH", "/settings", { style: "emerald" });
    await phone.locator("html[data-style=emerald]").waitFor({ timeout: 40_000 });
    t.diagnostic(`found each other again after ${Date.now() - broken} ms`);

    // The same code on another phone.
    const other = await (await pc.browser.newContext(PHONE)).newPage();
    await other.goto(`${site}#${code}`);
    await button(other, "Use it here in Safari").click();
    await other.getByText("This code doesn't work any more.").waitFor();

    // Taken off the list, with somebody else still on it.
    const second = (await at(pc, "POST", "/link", { do: "code" })).code;
    await at(pc, "DELETE", `/link/${devices.all[0].id}`);
    await phone.reload();
    await phone.getByRole("heading", { name: "This device was removed" }).waitFor({ timeout: 15_000 });
    await picture("removed");
    await phone.getByLabel("Code").fill(second);
    await button(phone, "Connect").click();
    await phone.getByLabel("Message", { exact: true }).waitFor();

    await pc.engine.end("SIGKILL");
    await phone.reload();
    await phone.getByRole("heading", { name: "Your computer can't be reached" }).waitFor({ timeout: 30_000 });
    await picture("away");
    assert.deepEqual(wrong, []);
  });
});
