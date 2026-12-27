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
export const python = join(root, "engine/.venv", windows ? "Scripts/python.exe" : "bin/python");
/** `L_AI_LANGUAGE=ar` or `de` runs the tests of the page in that language. */
const theirs = process.env.L_AI_LANGUAGE;
export const locale = { ar: "ar-IQ", de: "de-DE" }[theirs];
export const shots = join(root, "test-results", ...(theirs ? [theirs] : []));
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

export const freePort = async () => {
  const { createServer } = await import("node:net");
  return new Promise((done) => {
    const server = createServer().listen(0, "127.0.0.1", () => {
      const { port } = server.address();
      server.close(() => done(port));
    });
  });
};

/** Takes one entry of a drop-down list. */
export async function choose(page, list, name) {
  await list.click();
  await page.getByRole("option", { name, exact: true }).click();
}

/** What L-Ai's own tools ask. Never the real ones, also when a test has no server for them. */
const outside = (others = "http://127.0.0.1:9") => ({
  web: `${others}/exa/mcp`,
  parallel: `${others}/parallel/mcp`,
  pages: `${others}/pages`,
  weather: `${others}/weather`,
});

/** The fake model server, in the place of every program and cloud. */
const places = (address, others) => ({
  ...outside(others),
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
  constructor(data, port, models, env = {}, others) {
    this.others = others;
    this.data = data;
    this.env = env;
    this.models = models;
    this.port = port;
    this.waiting = [];
    this.opened = []; // what the shell would show in the person's browser
    this.noticed = []; // what it would tell on the desktop
    this.wished = []; // what else the shell was asked for
    this.desktop = {}; // what the person chose for it
  }
  async start() {
    this.process = start(
      ["-m", "l_ai", "--shell", "--port", String(this.port)],
      {
        L_AI_DATA: this.data,
        L_AI_PAGE: join(root, "web/dist"),
        DBUS_SESSION_BUS_ADDRESS: "unix:path=/nowhere/at/all", // never the keyring of whoever runs this
        L_AI_MICROPHONE: "/nowhere/at/all", // nor their room
        L_AI_SPEAKER: "/nowhere/at/all", // and no noise in it
        L_AI_TAILSCALE: "/nowhere/at/all", // never the one of whoever runs this
        L_AI_LINK: "/nowhere/at/all", // only where a test is about it
        L_AI_VOICE: join(this.data, "voice/stand-in"),
        L_AI_PROVIDERS: JSON.stringify(this.models ? places(this.models, this.others) : outside()),
        ...this.env,
      },
      "pipe",
    );
    const lines = createInterface({ input: this.process.stdout });
    lines.on("line", (line) => {
      const said = JSON.parse(line);
      if (said.open) this.opened.push(said.open);
      else if (said.notify) this.noticed.push(said.notify);
      else if (said.desktop) this.desktop = said.desktop;
      else if (said.do) this.wished.push(said);
      else this.waiting.shift()?.(said);
    });
    const said = await new Promise((done) => {
      this.waiting.push(done);
      this.process.once("exit", (code) => done({ ended: code }));
    });
    if (!said.ready) throw new Error(JSON.stringify(said));
    this.address = new URL(said.ready).origin;
    return said.ready;
  }
  /** Says something in the place of the shell. */
  say(message) {
    this.process.stdin.write(`${JSON.stringify(message)}\n`);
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

/** One of the fake servers: `model` or `connector`. */
export async function startFake(kind) {
  const fake = start([join(root, `tests/fakes/${kind}_server.py`), "--port", "0"]);
  const port = await new Promise((done, failed) => {
    createInterface({ input: fake.stdout }).once("line", done);
    fake.once("exit", () => failed(new Error(`the fake ${kind} server ended`)));
  });
  const address = `http://127.0.0.1:${port}`;
  const gone = new Promise((done) => fake.once("exit", done));
  return {
    address,
    end: () => {
      fake.kill("SIGKILL");
      return gone;
    },
  };
}

/** Adds a connector and agrees to everything it can do, without the page. */
async function connect(engine, address, name) {
  const login = await fetch(await engine.ticket(), {
    redirect: "manual",
  });
  const headers = { Cookie: login.headers.get("set-cookie").split(";")[0], Origin: engine.address };
  const ask = async (method, path, body) => {
    const answer = await fetch(`${engine.address}/api${path}`, {
      method,
      headers,
      body: JSON.stringify(body),
    });
    if (!answer.ok) throw new Error(`${path}: ${await answer.text()}`);
    return answer.json();
  };
  const { connector } = await ask("POST", "/connectors", { address, name });
  const tools = Object.fromEntries(
    connector.tools.map((one) => [one.name, { print: one.print, changes: one.changes }]),
  );
  await ask("PUT", `/connectors/${connector.id}/tools`, { tools });
  return connector.id;
}

/**
 * Ends by itself with the test. `fresh` shows the first start. plan: { fresh, model, settings, chats: [number of
 * messages, …], browser: "chromium" | "webkit", page: options, reminders: [[text, seconds from now], …], programs:
 * whether small ones can be run, speech: what is always heard, voice: whether replies can be read aloud, or how many
 * seconds each piece lasts at least, devices: [[name, seconds since it was there], …], args: more for the browser,
 * env: more for the engine, connectors: { name: kind } } - those are added and all their tools are agreed to. An empty
 * object only starts their server.
 */
export async function world(test, plan = {}) {
  if (theirs)
    plan = {
      ...plan,
      settings: { language: theirs, ...plan.settings },
      page: { locale, ...plan.page },
    };
  const folder = mkdtempSync(join(tmpdir(), "l-ai-test-"));
  const data = join(folder, "data");
  const ending = [() => rmSync(folder, { recursive: true, force: true, maxRetries: 10 })];
  const end = async () => {
    for (const one of ending.splice(0).reverse()) await one();
  };
  test?.after(end);
  const fakes = await Promise.all([startFake("model"), plan.connectors && startFake("connector")]);
  const [fake, others] = fakes;
  const models = fake.address;
  ending.push(...fakes.filter(Boolean).map((one) => one.end));
  const seeding = start([join(root, "tests/page/seed.py"), data, models, JSON.stringify(plan)]);
  const seeded = await new Promise((done) => seeding.once("exit", done));
  if (seeded !== 0) throw new Error("the test data wasn't made");
  const engine = new Engine(data, await freePort(), models, plan.env, others?.address);
  const login = await engine.start();
  ending.push(() => engine.end());
  const added = {};
  for (const [name, kind] of Object.entries(plan.connectors ?? {}))
    added[name] = await connect(engine, `${others.address}/${kind}/mcp`, name);
  const browser = await { chromium, webkit }[plan.browser ?? process.env.L_AI_BROWSER ?? "chromium"].launch({
    headless: !process.env.L_AI_SHOW,
    args: plan.args ?? [],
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
  if (theirs) (await import("./translated.mjs")).speakTheirs(page);
  await page.goto(plan.connectors ? await engine.ticket() : login);
  if (plan.fresh) await page.getByRole("heading", { level: 1 }).waitFor();
  else await page.locator("textarea").first().waitFor();
  return {
    engine,
    browser,
    context,
    page,
    problems,
    models,
    watch,
    endModels: fake.end,
    connectors: others && {
      address: others.address,
      ids: added,
      end: others.end,
      log: async () => (await fetch(`${others.address}/control`)).json(),
      control: (what) =>
        fetch(`${others.address}/control`, { method: "POST", body: JSON.stringify(what) }).then((answer) =>
          answer.json(),
        ),
    },
    /** What the model "doer" does on its own idea: lines like `call tool_name {"a": 1}`. */
    orders: (text) => fetch(`${models}/orders`, { method: "POST", body: text }),
    /** LM Studio answers only with this key from now on. */
    lock: (key) => fetch(`${models}/lock`, { method: "POST", body: key }),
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
