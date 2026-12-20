// The real engine with the fake model server, and a browser with the real page.
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { chromium, webkit } from "playwright";

export const root = fileURLToPath(new URL("../..", import.meta.url));
const windows = process.platform === "win32";
const python = join(root, "engine/.venv", windows ? "Scripts/python.exe" : "bin/python");
export const shots = join(root, "test-results");
mkdirSync(shots, { recursive: true });

const start = (parts, env = {}, stdin = "ignore") =>
  spawn(python, ["-X", "utf8", ...parts], {
    env: { ...process.env, ...env },
    stdio: [stdin, "pipe", "inherit"],
  });

async function until(check, what, seconds = 20) {
  const end = Date.now() + seconds * 1000;
  for (;;) {
    const found = await check();
    if (found) return found;
    if (Date.now() > end) throw new Error(`Waited ${seconds} s for ${what}`);
    await new Promise((done) => setTimeout(done, 20));
  }
}

export { until };

const freePort = async () => {
  const { createServer } = await import("node:net");
  return new Promise((done) => {
    const server = createServer().listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      server.close(() => done(port));
    });
  });
};

/** The fake model server, in the place of every program and cloud. */
const places = (address) => ({
  ollama: address,
  lmstudio: address,
  openai: `${address}/v1`,
  anthropic: `${address}/v1`,
  deepseek: `${address}/v1`,
  google: `${address}/v1beta`,
  openrouter: `${address}/many/v1`,
  files: `${address}/files`,
});

/** An engine that can be started, killed and started again on the same data. */
export class Engine {
  constructor(data, port, models) {
    this.data = data;
    this.models = models;
    this.port = port;
    this.waiting = [];
  }
  async start() {
    this.process = start(
      ["-m", "l_ai", "--shell", "--port", String(this.port)],
      {
        L_AI_DATA: this.data,
        L_AI_PAGE: join(root, "web/dist"),
        DBUS_SESSION_BUS_ADDRESS: "unix:path=/nowhere/at/all", // never the keyring of whoever runs this
        ...(this.models && { L_AI_PROVIDERS: JSON.stringify(places(this.models)) }),
      },
      "pipe",
    );
    const lines = createInterface({ input: this.process.stdout });
    lines.on("line", (line) => this.waiting.shift()?.(JSON.parse(line)));
    const said = await new Promise((done) => this.waiting.push(done));
    if (!said.ready) throw new Error(JSON.stringify(said));
    this.address = new URL(said.ready).origin;
    return said.ready;
  }
  async ticket() {
    const answer = new Promise((done) => this.waiting.push(done));
    this.process.stdin.write('{"want":"ticket","for":"test"}\n');
    return (await answer).ticket;
  }
  end(signal) {
    if (this.process.exitCode !== null || this.process.signalCode) return Promise.resolve();
    const gone = new Promise((done) => this.process.once("exit", done));
    if (signal) this.process.kill(signal);
    else this.process.stdin.end();
    return gone;
  }
}

/** The fake model server. */
export async function startModels() {
  const port = await freePort();
  const address = `http://127.0.0.1:${port}`;
  const fake = start([join(root, "tests/fakes/model_server.py"), "--port", String(port)]);
  const answers = () =>
    fetch(`${address}/log`).then(
      () => true,
      () => false,
    );
  await until(answers, "the fake models");
  const gone = new Promise((done) => fake.once("exit", done));
  return {
    address,
    end: () => {
      fake.kill("SIGKILL");
      return gone;
    },
  };
}

/**
 * Ends by itself with the test. `fresh` shows the first start. plan: { fresh, model, settings, chats: [number of messages, …], browser: "chromium" | "webkit", page: options }
 */
export async function world(test, plan = {}) {
  const folder = mkdtempSync(join(tmpdir(), "l-ai-test-"));
  const data = join(folder, "data");
  const ending = [() => rmSync(folder, { recursive: true, force: true, maxRetries: 10 })];
  const end = async () => {
    for (const one of ending.splice(0).reverse()) await one();
  };
  test?.after(end);
  const fake = await startModels();
  const models = fake.address;
  ending.push(fake.end);
  const seeding = start([join(root, "tests/page/seed.py"), data, models, JSON.stringify(plan)]);
  const seeded = await new Promise((done) => seeding.once("exit", done));
  if (seeded !== 0) throw new Error("the test data wasn't made");
  const engine = new Engine(data, await freePort(), models);
  const login = await engine.start();
  ending.push(() => engine.end());
  const browser = await { chromium, webkit }[plan.browser ?? process.env.L_AI_BROWSER ?? "chromium"].launch({
    headless: !process.env.L_AI_SHOW,
  });
  ending.push(() => browser.close());
  const context = await browser.newContext({ viewport: { width: 1180, height: 800 }, ...plan.page });
  context.setDefaultTimeout(10_000);
  const problems = [];
  const watch = (page) => {
    page.on("pageerror", (error) => problems.push(String(error)));
    page.on("console", (message) => {
      if (
        message.type() === "error" &&
        !/ERR_CONNECTION_REFUSED|Failed to load resource/.test(message.text())
      )
        problems.push(message.text());
    });
    return page;
  };
  const page = watch(await context.newPage());
  await page.goto(login);
  if (plan.fresh) await page.getByRole("heading", { level: 1 }).waitFor();
  else await page.getByLabel("Message", { exact: true }).waitFor();
  return {
    engine,
    browser,
    context,
    page,
    problems,
    endModels: fake.end,
    log: async () => (await fetch(`${models}/log`)).json(),
    open: async (path = "") => {
      const other = watch(await context.newPage());
      await other.goto(engine.address + path);
      return other;
    },
    say: async (text, where = page) => {
      await where.getByLabel("Message", { exact: true }).fill(text);
      await where.getByRole("button", { name: "Send", exact: true }).click();
    },
    reply: (where = page) => where.locator(".reply").last(),
    finished: async (where = page, seconds = 30) => {
      await where.locator(".reply:last-child:not([data-arriving])").waitFor({ timeout: seconds * 1000 });
    },
    close: end,
  };
}
