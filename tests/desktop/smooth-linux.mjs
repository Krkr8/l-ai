// The measurements of tests/page/smooth.mjs, in the real Linux window (WebKitGTK), driven by WebKitWebDriver.
//
//   dbus-run-session -- python3 tests/desktop/session.py node tests/desktop/smooth-linux.mjs <path of l-ai>
import { spawn, spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import { install, Report } from "../page/meter.mjs";
import { root, shots, startFake } from "../page/world.mjs";

const program = resolve(process.argv[2]);
const folder = mkdtempSync(join(tmpdir(), "l-ai-smooth-"));
mkdirSync(shots, { recursive: true });
const models = await startFake("model");
const python = join(root, "engine/.venv/bin/python");
const plan = {
  model: "steady",
  chats: [40, 30, 1000, 60],
  settings: JSON.parse(process.env.L_AI_SETTINGS ?? "{}"),
};
spawnSync(
  python,
  [join(root, "tests/page/seed.py"), join(folder, "data"), models.address, JSON.stringify(plan)],
  {
    stdio: "inherit",
  },
);
const driver = spawn("WebKitWebDriver", ["--port=4456"], {
  env: { ...process.env, L_AI_DATA: join(folder, "data"), TAURI_WEBVIEW_AUTOMATION: "true" },
  stdio: process.env.L_AI_LOUD ? "inherit" : "ignore",
});
const ask = async (method, path, body) => {
  const answer = await fetch(`http://127.0.0.1:4456${path}`, {
    method,
    headers: { "Content-Type": "application/json" },
    body: body && JSON.stringify(body),
    signal: AbortSignal.timeout(15_000),
  });
  const { value } = await answer.json();
  if (value?.error) throw new Error(`${value.error}: ${value.message}`);
  return value;
};
const until = async (check, what) => {
  let problem = "";
  for (const end = Date.now() + 15_000; Date.now() < end; await sleep(30)) {
    const found = await check().catch((error) => {
      problem = error.message;
    });
    if (found) return found;
  }
  throw new Error(`waited for ${what}: ${problem}`);
};

const report = new Report();
let here = "";
try {
  const capabilities = { alwaysMatch: { "webkitgtk:browserOptions": { binary: program, args: [] } } };
  const started = performance.now();
  const session = await until(() => ask("POST", "/session", { capabilities }), "the window");
  here = `/session/${session.sessionId}`;
  const run = (script, ...args) => ask("POST", `${here}/execute/sync`, { script, args });
  const wait = (script, ...args) => ask("POST", `${here}/execute/async`, { script, args });
  const act = (...actions) => ask("POST", `${here}/actions`, { actions });
  const keys = (text, pause = 45) =>
    act({
      type: "key",
      id: "keys",
      actions: [...text].flatMap((value) => [
        { type: "keyDown", value },
        { type: "keyUp", value },
        { type: "pause", duration: pause },
      ]),
    });
  const held = (key, value) =>
    act({
      type: "key",
      id: "keys",
      actions: [
        { type: "keyDown", value: key },
        { type: "keyDown", value },
        { type: "keyUp", value },
        { type: "keyUp", value: key },
      ],
    });
  await until(() => run("return document.querySelectorAll('.side .chat').length === 4"), "the chats");
  report.check("from the start to a usable window, in ms", performance.now() - started, 2000);
  await run(`(${install})()`);
  const start = (blocks = false) => run("window.meter.start(arguments[0])", blocks);
  const end = () => run("return window.meter.end()");

  await wait("window.meter.open(1).then(arguments[0])");
  await sleep(500);
  await start(true);
  await run("window.meter.spoil()");
  await sleep(600);
  report.proof(await end());

  await run("document.querySelector('.box textarea').focus()");
  await keys("Tell me a lot", 0);
  await keys("\uE007");
  await until(() => run("return !!document.querySelector('.reply[data-arriving] .markdown')"), "the reply");
  await start(true);
  await sleep(6000);
  report.moved("a reply arriving", await end());
  writeFileSync(join(shots, "window.png"), Buffer.from(await ask("GET", `${here}/screenshot`), "base64"));
  await start();
  await sleep(2000);
  report.frames("a reply arriving", await end());

  await start();
  await keys("Typing while it writes, quickly and for a while. ");
  report.frames("typing", await end());

  const title = await ask("POST", `${here}/element`, { using: "css selector", value: ".top .title" });
  await start();
  for (let number = 0; number < 4; number++) {
    await ask("POST", `${here}/element/${Object.values(title)[0]}/click`, {});
    await sleep(260);
    await keys("\uE00C", 0);
    await sleep(260);
  }
  for (let number = 0; number < 2; number++) {
    await held("\uE009", "k");
    await sleep(350);
    await keys("\uE00C", 0);
    await sleep(300);
  }
  report.frames("menus and search", await end());

  const first = () => run("return document.querySelector('.column [data-message]').dataset.message");
  const before = await first();
  // The driver's wheel doesn't reach the page, its keys do.
  await run("document.querySelector('.conversation').focus()");
  await start();
  await keys("\uE00E".repeat(16), 120);
  await keys("\uE013".repeat(20), 40);
  await keys("\uE00F".repeat(6), 120);
  report.frames("scrolling", await end());
  if ((await first()) === before) throw new Error("no older messages were shown");
  await run("document.querySelector('.round').click()");

  const times = [];
  for (const row of [3, 1, 2, 3, 1, 0, 1]) {
    times.push(await wait("window.meter.open(arguments[0]).then(arguments[1])", row));
    await sleep(200);
  }
  console.log(`         switching: ${times.map((one) => one.toFixed(0)).join(", ")} ms`);
  report.check("switching to another chat in ms", Math.max(...times), 100);
} catch (error) {
  report.failed = true;
  console.log(error.stack);
} finally {
  if (here) await ask("DELETE", here).catch(() => {});
  driver.kill();
  models.end();
  rmSync(folder, { recursive: true, force: true, maxRetries: 10 });
}
process.exit(report.failed ? 1 : 0);
