// Tests the packaged app the way a person meets it: install, open, close, open again, the quick box, quit, kill,
// update, uninstall.
//
//   Windows:  tests/desktop/as-user.ps1 <older-setup.exe> <newer-setup.exe>               (only on GitHub)
//   Linux:    node tests/desktop/packaged.mjs <older.deb> <newer.deb>      (as root, with a display)
//   Linux:    node tests/desktop/packaged.mjs <older.AppImage> [<newer.AppImage>]
//
// Updating from within the app needs the .sig files beside the newer installer, as the build makes them.
import assert from "node:assert/strict";
import { execFileSync, spawn, spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  chmodSync,
  copyFileSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  renameSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

const windows = process.platform === "win32";
const [first, second] = process.argv.slice(2).map((path) => resolve(path));
const shots = resolve("test-results");
mkdirSync(shots, { recursive: true });
const VERSION = /L-Ai \d+\.\d+\.\d+/; // it stands in Settings
const data = mkdtempSync(join(tmpdir(), "l-ai-data-"));
const config = mkdtempSync(join(tmpdir(), "l-ai-config-")); // of the person, where programs that start by themselves stand
const env = { ...process.env, L_AI_DATA: data, ...(windows ? {} : { XDG_CONFIG_HOME: config }) };
const run = (program, ...rest) =>
  execFileSync(program, rest, { encoding: "utf8", env, stdio: ["ignore", "pipe", "pipe"] }).trim();
const powershell = (script) => run("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script);

/** xdotool gives up when any window closes while it looks through them, so it may look again. */
const search = (...rest) =>
  until("xdotool to find it", () => run("xdotool", "search", "--onlyvisible", "--name", ...rest), 5);

async function until(what, check, seconds = 20) {
  const end = Date.now() + seconds * 1000;
  for (;;) {
    let problem = "";
    try {
      const found = await check();
      if (found) return found;
    } catch (error) {
      problem = error.message; // a window can go away while it is being looked at
    }
    if (Date.now() > end) throw new Error(`Waited ${seconds} s for: ${what} ${problem}`);
    await sleep(100);
  }
}

/** The ids of every engine on this computer, and of everything else that runs from the installed folder. */
function engines() {
  if (windows) {
    const script = `Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like '*l_ai --shell*' } | ForEach-Object { $_.ProcessId }`;
    return powershell(script).split(/\s+/).filter(Boolean);
  }
  try {
    return run("pgrep", "-f", "m l_ai --shell").split("\n");
  } catch {
    return [];
  }
}

const end = (id) => {
  try {
    process.kill(Number(id), "SIGKILL");
  } catch {
    // It has ended by itself.
  }
};

/** Every process of the open app: how much memory it has for itself, and its processor time until now in ms. */
function used() {
  if (windows) {
    const script = `$all = Get-CimInstance Win32_Process; $ids = @($all | Where-Object Name -eq 'l-ai.exe' | ForEach-Object ProcessId)
      do { $more = @($all | Where-Object { $ids -contains $_.ParentProcessId -and $ids -notcontains $_.ProcessId } | ForEach-Object ProcessId); $ids += $more } while ($more)
      $all | Where-Object { $ids -contains $_.ProcessId } | ForEach-Object { "$($_.ProcessId) $($_.Name) $([long]$_.PrivatePageCount) $(($_.KernelModeTime + $_.UserModeTime) / 10000)" }`;
    return powershell(script)
      .split(/\r?\n/)
      .map((line) => line.split(" "))
      .map(([id, name, bytes, ms]) => ({ id, name, mb: bytes / 1e6, ms: Number(ms) }));
  }
  const kids = (id) => {
    const found = spawnSync("pgrep", ["-P", id], { encoding: "utf8" }).stdout.split("\n").filter(Boolean);
    return [id, ...found.flatMap(kids)];
  };
  return run("pgrep", "-x", "l-ai")
    .split("\n")
    .flatMap(kids)
    .filter((id, at, all) => all.indexOf(id) === at)
    .flatMap((id) => {
      try {
        const [, name, rest] = readFileSync(`/proc/${id}/stat`, "utf8").match(/\((.*)\) (.*)/);
        const [user, system] = rest.split(" ").slice(11, 13).map(Number);
        const kb = readFileSync(`/proc/${id}/smaps_rollup`, "utf8").match(/^Pss:\s+(\d+)/m)[1];
        return [{ id, name, mb: kb / 1000, ms: (user + system) * 10 }];
      } catch (error) {
        if (existsSync(`/proc/${id}/smaps_rollup`)) throw error;
        return []; // it ended while it was looked at
      }
    });
}

/** The processes that draw the pages. With [all] on Windows the one that all of them hang on. */
function drawing(all = false) {
  const ours = used();
  if (!windows) return ours.filter((one) => one.name === "WebKitWebProces").map((one) => one.id);
  const which = all ? "-notlike '*--type=*'" : "-like '*--type=renderer*'";
  const script = `Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'" | Where-Object { $_.CommandLine ${which} } | ForEach-Object { $_.ProcessId }`;
  const found = powershell(script).split(/\s+/);
  return ours.map((one) => one.id).filter((id) => found.includes(id));
}

/** The lines over which the open pages listen to the engine. The engine ends every other one after 5 s of silence. */
function lines() {
  if (windows)
    return powershell(
      "Get-NetTCPConnection -RemotePort 8750 -State Established -ErrorAction SilentlyContinue | ForEach-Object { $_.LocalPort }; exit 0",
    )
      .split(/\s+/)
      .filter(Boolean);
  return readFileSync("/proc/net/tcp", "utf8")
    .split("\n")
    .map((line) => line.trim().split(/\s+/))
    .filter(
      ([, , there, state]) => there?.endsWith(`:${(8750).toString(16).toUpperCase()}`) && state === "01",
    )
    .map(([, here]) => here);
}

/** What PowerShell needs to look at windows and to press keys. */
const WINDOWS = `Add-Type -Namespace W -Name N -MemberDefinition '
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern IntPtr FindWindow(string c, string n);
  [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
  [DllImport("user32.dll")] public static extern bool MoveWindow(IntPtr h, int x, int y, int w, int t, bool r);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, int[] r);
  [DllImport("user32.dll")] public static extern void keybd_event(byte k, byte s, uint f, UIntPtr e);
  public static bool Seen(string n) { var h = FindWindow(null, n); return h != IntPtr.Zero && IsWindowVisible(h); }
  public static bool Move(string n, int x, int y, int w, int t) { return MoveWindow(FindWindow(null, n), x, y, w, t, true); }
  public static string Place(string n) { var r = new int[4]; GetWindowRect(FindWindow(null, n), r);
    return "X=" + r[0] + " Y=" + r[1] + " WIDTH=" + (r[2] - r[0]) + " HEIGHT=" + (r[3] - r[1]); }
  public static void Press(byte[] keys) { foreach (var k in keys) keybd_event(k, 0, 0, UIntPtr.Zero);
    System.Array.Reverse(keys); foreach (var k in keys) keybd_event(k, 0, 2, UIntPtr.Zero); }
  public static long Measure(byte[] keys, string n) { var w = System.Diagnostics.Stopwatch.StartNew(); Press(keys);
    while (!Seen(n) && w.ElapsedMilliseconds < 5000) System.Threading.Thread.Sleep(1); return w.ElapsedMilliseconds; }'`;

/** On Windows as-user.ps1 presses the keys: no program of an ordinary person may do that over any other window. */
async function hands(script) {
  const [part, ask, said] = ["ask.part", "ask.ps1", "said"].map((name) => join(process.env.L_AI_HANDS, name));
  rmSync(said, { force: true });
  writeFileSync(part, `${WINDOWS}\n${script}`);
  renameSync(part, ask);
  return (await until("the keys", () => existsSync(said) && `${readFileSync(said, "utf8")} `)).trim();
}

/** Presses the keys of the quick box, and measures until it can be seen. */
async function measured() {
  // Ctrl, Alt, Space
  if (windows) return Number(await hands(`[W.N]::Measure([byte[]](0x11, 0x12, 0x20), "L-Ai quick box")`));
  // Looks again and again without a pause. (`xdotool search --sync` looks only twice a second.)
  const script = `s=$(date +%s%N); xdotool key ctrl+alt+space
    until xdotool search --onlyvisible --name '^L-Ai quick box$' > /dev/null 2>&1; do
      [ $(( $(date +%s%N) - s )) -gt 5000000000 ] && break; done
    echo $(( ($(date +%s%N) - s) / 1000000 ))`;
  return Number(run("bash", "-c", script));
}

const press = (key) => (windows ? hands("[W.N]::Press([byte[]](0x1B))") : run("xdotool", "key", key));

/** A real signature, with another one in its middle: one by another key looks the same. */
function forged(signature) {
  const text = Buffer.from(signature, "base64").toString();
  const lines = text.split("\n");
  const inside = Buffer.from(lines[1], "base64");
  inside[40] ^= 1;
  lines[1] = inside.toString("base64");
  return Buffer.from(lines.join("\n")).toString("base64");
}

const system = windows
  ? {
      folder: join(process.env.LOCALAPPDATA, "L-Ai"),
      program: join(process.env.LOCALAPPDATA, "L-Ai", "l-ai.exe"),
      install: (file) => run(file, "/S"),
      uninstall: () => run(join(process.env.LOCALAPPDATA, "L-Ai", "uninstall.exe"), "/S"),
      close: (app) => powershell(`(Get-Process -Id ${app.pid}).CloseMainWindow()`),
      hasWindow: () => seen("L-Ai"),
      starts: () =>
        powershell(`(Get-ItemProperty HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Run)."L-Ai"`),
      // Another program may not push itself in front on Windows, so the window is put away instead.
      cover: (app) =>
        powershell(
          `Add-Type -Namespace W -Name S -MemberDefinition '[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);'; [void][W.S]::ShowWindow((Get-Process -Id ${app.pid}).MainWindowHandle, 6)`,
        ),
      uncover: () => {},
      inFront: (app) =>
        powershell(
          `Add-Type -Namespace W -Name U -MemberDefinition '[DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow(); [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint p);'; $p = 0; [void][W.U]::GetWindowThreadProcessId([W.U]::GetForegroundWindow(), [ref]$p); $p`,
        ) === String(app.pid),
    }
  : {
      covers: [],
      program: first.endsWith(".deb") ? "/usr/bin/l-ai" : first,
      folder: "/usr/lib/L-Ai",
      install: (file) => first.endsWith(".deb") && run("dpkg", "-i", file),
      uninstall: () => first.endsWith(".deb") && run("dpkg", "-r", run("dpkg-deb", "-f", first, "Package")),
      close: () => run("wmctrl", "-F", "-c", "L-Ai"),
      hasWindow: () => seen("L-Ai"),
      starts: () => {
        const file = join(config, "autostart", "L-Ai.desktop");
        return existsSync(file) ? readFileSync(file, "utf8").match(/^Exec=(.*)$/m)[1] : "";
      },
      cover: () => {
        system.covers.push(spawn("xterm", ["-T", "cover"], { stdio: "ignore", env }));
      },
      uncover: () => {
        for (const cover of system.covers.splice(0)) cover.kill();
      },
      inFront: () => run("xdotool", "getactivewindow", "getwindowname") === "L-Ai",
    };

/** Whether a window with exactly this name can be seen. */
function seen(name) {
  if (windows) return powershell(`${WINDOWS}; [W.N]::Seen("${name}")`) === "True";
  try {
    return run("xdotool", "search", "--onlyvisible", "--name", `^${name}$`) !== "";
  } catch {
    return false;
  }
}

/** Asks the engine, like the page does. */
async function api(path, values, method = "POST") {
  const headers = {
    Cookie: `l-ai-8750=${readFileSync(join(data, "session.key"), "utf8")}`,
    Origin: "http://127.0.0.1:8750",
  };
  const answer = await fetch(
    `http://127.0.0.1:8750/api${path}`,
    values ? { method, headers, body: JSON.stringify(values) } : { headers },
  );
  assert.ok(answer.ok, `${path}: ${answer.status}`);
  return answer.json();
}

/** Ends it like "Quit" beside the clock does. */
const quit = async (app) => {
  run(system.program, "--quit");
  if (app) assert.equal(await app.ended, 0);
  await gone();
};

const open = async () => {
  const app = spawn(system.program, [], { env, stdio: "ignore" });
  app.ended = new Promise((done) => app.on("exit", (code) => done(code ?? "killed")));
  await until("the window", () => system.hasWindow(app));
  await until("one engine", () => engines().length === 1);
  return app;
};
const gone = () => until("no engine left", () => engines().length === 0, 5);

/** Opens the app under a driver that can work in the page. [visit] gets a way to run code there. */
async function look(name, visit) {
  if (windows) {
    const { chromium } = await import("playwright");
    const app = spawn(system.program, [], {
      env: { ...env, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: "--remote-debugging-port=9333" },
      stdio: "ignore",
    });
    const connect = () => chromium.connectOverCDP("http://127.0.0.1:9333");
    // The very first start on a new computer can take long: Windows makes its web view ready then.
    const browser = await until("a way to look into the window", connect, 60);
    const page = await until("the page", () =>
      browser
        .contexts()
        .flatMap((context) => context.pages())
        .find((found) => /^http:\/\/127\.0\.0\.1:\d+\/(?!.*quick)/.test(found.url())),
    );
    const ended = new Promise((done) => app.on("exit", done));
    const result = await visit((code) => page.evaluate(`(async () => { ${code} })()`));
    await page.screenshot({ path: join(shots, `${name}.png`) });
    run(system.program, "--quit");
    await ended;
    return result;
  }
  const driver = spawn("WebKitWebDriver", ["--port=4455"], {
    env: { ...env, TAURI_WEBVIEW_AUTOMATION: "true" },
    stdio: "ignore",
  });
  try {
    const ask = async (method, path, body) => {
      const answer = await fetch(`http://127.0.0.1:4455${path}`, {
        method,
        headers: { "Content-Type": "application/json" },
        body: body && JSON.stringify(body),
      });
      return (await answer.json()).value;
    };
    const capabilities = {
      alwaysMatch: { "webkitgtk:browserOptions": { binary: system.program, args: [] } },
    };
    const session = await until("the driver", () =>
      ask("POST", "/session", { capabilities }).catch(() => null),
    );
    assert.ok(session.sessionId, JSON.stringify(session));
    const here = `/session/${session.sessionId}`;
    const result = await visit(async (code) => {
      const found = await ask("POST", `${here}/execute/async`, {
        script: `const done = arguments[0]; (async () => { ${code} })().then((value) => done({ value }), (error) => done({ error: String(error) }));`,
        args: [],
      });
      if (!found || found.error) throw new Error(found?.error ?? "no answer");
      return found.value;
    });
    writeFileSync(join(shots, `${name}.png`), Buffer.from(await ask("GET", `${here}/screenshot`), "base64"));
    // Ending the driver's session alone sometimes left the window open.
    run(system.program, "--quit");
    await until("the window to close", () => !system.hasWindow());
    await ask("DELETE", here).catch(() => {});
    return result;
  } finally {
    driver.kill();
  }
}

const API = `const api = async (path, values, method = "POST") => {
  const answer = await fetch("/api" + path, values ? { method, body: JSON.stringify(values) } : {});
  if (!answer.ok) throw new Error(path + ": " + (await answer.text()));
  return answer.json();
};`;

/** What stands in Settings, the version too. Before that, the first start is put behind us. */
const read = (name) =>
  look(name, async (run) => {
    await until("the page", () => run("return document.querySelector('h1, textarea') !== null"));
    const first = await run("return document.body.innerText");
    await run(
      `${API} await api("/settings", { welcomed: true }, "PATCH"); location.hash = "#/settings/about"`,
    );
    const text = await until("the version", async () => {
      const found = await run("return document.body.innerText");
      return VERSION.test(found) && found;
    });
    return `${first}\n${text}`;
  });

/** A very small model that can talk a little. */
async function tinyModel() {
  if (process.env.L_AI_TINY) return process.env.L_AI_TINY;
  const address =
    "https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF/resolve/09816acd5d99df7be770d85ea30822623dab342c/SmolLM2-135M-Instruct-Q4_K_M.gguf";
  const answer = await fetch(address);
  assert.ok(answer.ok, `the small model: ${answer.status}`);
  const content = Buffer.from(await answer.arrayBuffer());
  const hash = createHash("sha256").update(content).digest("hex");
  assert.equal(hash, "2e8040ceae7815abe0dcb3540b9995eaa1fa0d2ca9e797d0a635ae4433c68c2d");
  // On GitHub's Windows this is another drive than the one L-Ai keeps its data on.
  const folder = resolve("a folder of the person");
  mkdirSync(folder, { recursive: true });
  const path = join(folder, "a small model.gguf");
  writeFileSync(path, content);
  return path;
}

function modelServers() {
  if (windows)
    return powershell(
      "Get-Process llama-server -ErrorAction SilentlyContinue | ForEach-Object { $_.Id }; exit 0",
    )
      .split(/\s+/)
      .filter(Boolean);
  try {
    return run("pgrep", "-x", "llama-server").split("\n");
  } catch {
    return [];
  }
}

const checks = {
  "installs without asking anything": async () => {
    system.install(first);
    assert.ok(existsSync(system.program));
  },
  "opens and shows the page": async () => {
    const text = await read("page");
    assert.match(text, /What should your assistant be called/, "the first start");
    assert.match(text, VERSION);
    await gone();
  },
  "fetches llama.cpp and answers with a model file": async () => {
    const path = await tinyModel();
    await look("model", async (run) => {
      await until("the page", () => run("return document.querySelector('h1, textarea') !== null"));
      const chat = await run(`${API}
        const { model } = await api("/model-files", { path: ${JSON.stringify(path)} });
        const { chat } = await api("/chats", { model, key: "packaged", text: "Say hello to Robin." });
        location.hash = "#/chat/" + chat.id;
        return chat.id;`);
      const started = Date.now();
      const reply = await until(
        "a reply",
        async () => {
          const last = await run(`${API} return (await api("/chats/${chat}")).messages.at(-1)`);
          return last.role === "assistant" && last.state !== "writing" && last;
        },
        150,
      );
      assert.equal(reply.state, "done", JSON.stringify(reply.problem));
      const said = reply.parts.filter((part) => part.kind === "text").map((part) => part.text);
      assert.ok(said.join("").trim(), "an empty answer");
      console.log(
        `     after ${((Date.now() - started) / 1000).toFixed(1)} s: ${said.join("").slice(0, 90)}`,
      );
      assert.equal(modelServers().length, 1);
      console.log(`     the file: ${path}, the data: ${data}`);
      assert.ok(!existsSync(join(data, "models", "a small model.gguf")), "the file was copied");
      // The page has less room when everything in it is larger.
      const wide = () => run("return innerWidth");
      const usual = await wide();
      const zoom = (percent) => run(`${API} await api("/settings", { zoom: ${percent} }, "PATCH")`);
      await zoom(200);
      await until("everything to be twice as large", async () => Math.abs((await wide()) * 2 - usual) < 4);
      await zoom(100);
      await until("the usual size", async () => (await wide()) === usual);
      await run(`${API} await api("/pause", { on: true })`);
      await until("its memory to be free", () => modelServers().length === 0, 2);
      await run(`${API} await api("/pause", { on: false }); await api("/messages/${reply.id}/retry", {})`);
      await until("the model again", () => modelServers().length === 1, 60);
    });
    await gone();
    await until("no model left behind", () => modelServers().length === 0, 5);
  },
  "a second start brings the open window forward": async () => {
    const app = await open();
    system.cover(app);
    await until("another window in front", () => !system.inFront(app));
    const again = spawn(system.program, [], { env, stdio: "ignore" });
    const code = await new Promise((done) => again.on("exit", done));
    assert.equal(code, 0);
    await until("the window in front", () => system.inFront(app));
    assert.equal(engines().length, 1);
    system.uncover();
    await quit(app);
  },
  "closing the window keeps it running, and it comes back at once": async () => {
    const app = await open();
    system.close(app);
    await until("the window to go", () => !system.hasWindow());
    await sleep(1000);
    assert.equal(engines().length, 1, "it ended");
    const started = Date.now();
    spawn(system.program, [], { env, stdio: "ignore" });
    await until("the window again", () => system.hasWindow());
    console.log(`     back after ${Date.now() - started} ms, with starting the program once more`);
    await quit(app);
  },
  "rests while nobody uses it": async () => {
    const app = await open();
    const notes = [];
    for (const what of ["open", "in the tray"]) {
      if (what !== "open") {
        system.close(app);
        await until("the window to go", () => !system.hasWindow());
      }
      await sleep(8000);
      const before = new Map(used().map((one) => [one.id, one.ms]));
      const started = Date.now();
      await sleep(15_000);
      const now = used();
      const spent = now.reduce((sum, one) => sum + one.ms - (before.get(one.id) ?? 0), 0);
      const part = (100 * spent) / (Date.now() - started);
      const memory = now.reduce((sum, one) => sum + one.mb, 0);
      const list = now.map((one) => `${one.name} ${one.mb.toFixed(0)}`).join(", ");
      notes.push(`${what}: ${memory.toFixed(0)} MB (${list}), ${part.toFixed(1)}% of one processor core`);
      console.log(`     ${notes.at(-1)}`);
      assert.ok(now.length >= 3, "not all of its processes were found");
      assert.ok(part < 5, "it is busy with something");
      assert.ok(memory < 700, "it uses a lot of memory");
    }
    await quit(app);
  },
  "closes for good when the person wants that": async () => {
    const app = await open();
    await api("/settings", { keep_running: false }, "PATCH");
    system.close(app);
    assert.equal(await app.ended, 0);
    await gone();
  },
  "comes back with the size it had": async () => {
    const sizes = async () => {
      const found = windows
        ? powershell(`${WINDOWS}; [W.N]::Place("L-Ai")`)
        : await search("^L-Ai$", "getwindowgeometry", "--shell");
      const [x, y, w, h] = ["X", "Y", "WIDTH", "HEIGHT"].map((one) =>
        Number(found.match(new RegExp(`${one}=(-?\\d+)`))[1]),
      );
      return { x, y, w, h };
    };
    const first = await open();
    if (windows) powershell(`${WINDOWS}; [W.N]::Move("L-Ai", 60, 40, 900, 620)`);
    else {
      const window = await search("^L-Ai$");
      run("xdotool", "windowmove", window, "60", "60", "windowsize", window, "900", "620");
    }
    await sleep(700);
    const before = await sizes();
    assert.ok(Math.abs(before.w - 900) < 30, JSON.stringify(before));
    await quit(first);
    const again = await open();
    await sleep(700);
    const after = await sizes();
    for (const one of ["x", "y", "w", "h"])
      assert.ok(
        Math.abs(after[one] - before[one]) <= 2,
        `${JSON.stringify(before)} ${JSON.stringify(after)}`,
      );
    await quit(again);
  },
  "starts with the computer when it should, without a window": async () => {
    const app = await open();
    await api("/settings", { start_with_system: true }, "PATCH");
    const command = await until("the entry", () => system.starts());
    assert.ok(command.includes(system.program) && command.endsWith("--hidden"), command);
    await quit(app);
    const hidden = spawn(system.program, ["--hidden"], { env, stdio: "ignore" });
    hidden.ended = new Promise((done) => hidden.on("exit", (code) => done(code ?? "killed")));
    await until("the engine", () => engines().length === 1);
    await sleep(2500);
    assert.equal(system.hasWindow(), false);
    spawn(system.program, [], { env, stdio: "ignore" });
    await until("the window", () => system.hasWindow());
    await api("/settings", { start_with_system: false }, "PATCH");
    await until("no entry", () => !system.starts());
    await quit(hidden);
  },
  "the quick box comes over other windows within 200 ms": async () => {
    const app = await open();
    await api("/settings", { welcomed: true, keep_running: true }, "PATCH");
    await until("the keys to work", async () => (await api("/state")).desktop.shortcut === "works");
    system.cover(app);
    await sleep(3000); // it gets ready in the background
    const times = [];
    for (let i = 0; i < 6; i++) {
      times.push(await measured());
      await sleep(400);
      assert.equal(seen("L-Ai quick box"), true);
      await press("Escape");
      await until("the box to hide", () => !seen("L-Ai quick box"));
      await sleep(200);
    }
    console.log(`     after ${times.join(", ")} ms`);
    assert.ok(Math.max(...times) <= 200, "too slow");
    system.uncover();
    await quit(app);
  },
  "an engine that keeps ending can be started again": async () => {
    await look("stopped", async (run) => {
      await until("the page", () => run("return document.querySelector('h1, textarea') !== null"));
      const mode = (await run("return matchMedia('(prefers-color-scheme: dark)').matches"))
        ? "light"
        : "dark";
      await run(`${API} await api("/settings", { welcomed: true, mode: "${mode}" }, "PATCH")`);
      await run("location.hash = '#/settings/desktop'");
      const text = () => run("return document.body?.innerText ?? ''");
      const stop = async () => {
        await until("no more tries", async () => {
          for (const id of engines()) end(id);
          return /L-Ai has stopped/.test(await text());
        });
      };
      await stop();
      await sleep(1500);
      assert.equal(engines().length, 0, "it was started again by nobody");
      const behind = await run("return getComputedStyle(document.documentElement).backgroundColor");
      assert.equal(behind, mode === "light" ? "rgb(251, 251, 252)" : "rgb(23, 24, 27)", `it is ${mode} too`);
      await run("document.querySelector('a.main').click()");
      await until("the page again", () => run("return document.querySelector('.settings') !== null"));
      assert.equal(await run("return location.hash"), "#/settings/desktop", "the place where it was");
      await stop();
      spawn(system.program, [], { env, stdio: "ignore" }); // opening it once more helps too
      await until("the page again", () => run("return document.querySelector('.settings') !== null"));
      assert.equal(engines().length, 1);
      // One crash is put right without a word, and Quit works in the meantime too.
      await run("window.before = true");
      end(engines()[0]);
      await until("a new page", () =>
        run("return !window.before && document.querySelector('.settings') !== null"),
      );
    });
    await gone();
  },
  "a page that crashes comes back, but no window that was closed": async () => {
    const app = await open();
    /** How many pages are drawn and listen. Lines of what they asked for before can stay a while, so not the lines alone. */
    const listening = async () => {
      await sleep(6000);
      let least = drawing().length;
      for (let n = 0; n < 5; n++) {
        least = Math.min(least, lines().length);
        await sleep(400);
      }
      return least;
    };
    await sleep(6000); // the first start asks for more
    const all = await listening();
    assert.ok(all > 0, "no page listens");
    const crash = (everything) => {
      const ended = drawing(everything);
      assert.ok(ended.length, "no process of a page was found");
      for (const id of ended) end(id);
      return () => until("a new page", () => drawing().some((id) => !ended.includes(id)));
    };
    if (windows) {
      await crash()();
      await sleep(1000);
    }
    await crash(true)(); // on Windows nothing is left of the web view then, so the window is a new one
    await until("the window", () => system.hasWindow());
    assert.equal(await listening(), all, "not every page came back");
    if (windows) await sleep(60_000); // it tries no more than three times a minute
    await crash()();
    system.close(app); // while its page still loads
    assert.equal(await listening(), all, "not every page came back after the window was closed");
    assert.equal(system.hasWindow(), false, "a page that was ready opened the window");
    crash();
    assert.equal(await listening(), all - 1, "the page of a closed window waits until it is wanted");
    assert.equal(system.hasWindow(), false, "a crash opened the window");
    const engine = engines()[0];
    end(engine);
    await until("a new engine", () => engines().some((id) => id !== engine));
    assert.ok((await listening()) >= all - 1, "the new engine has no pages");
    assert.equal(system.hasWindow(), false, "a new engine opened the window");
    spawn(system.program, [], { env, stdio: "ignore" });
    await until("the window again", () => system.hasWindow());
    assert.equal(await listening(), all, "not every page is back");
    assert.equal(engines().length, 1);
    await quit(app);
  },
  "killing it by force leaves nothing behind": async () => {
    const app = await open();
    if (first.endsWith(".AppImage"))
      run("pkill", "-KILL", "-x", "l-ai"); // what was started is only its wrapper
    else app.kill("SIGKILL");
    await app.ended;
    await gone();
  },
  "a newer version replaces the engine of a running older one": async () => {
    if (!second || first.endsWith(".AppImage")) return "skipped: that is for installers";
    const before = await read("before-update");
    const app = await open();
    system.install(second);
    if (windows) await app.ended;
    else {
      // Linux lets the older one run on, with its files gone. Opening the app again has to bring the newer one.
      const old = engines()[0];
      spawn(system.program, [], { env, stdio: "ignore" });
      await until("the newer engine", () => engines().length === 1 && engines()[0] !== old);
      await until("its window", () => system.hasWindow());
      run(system.program, "--quit");
    }
    await gone();
    const after = await read("after-update");
    assert.notEqual(before, after);
    console.log(`     ${before.match(VERSION)[0]} became ${after.match(VERSION)[0]}`);
  },
  "updates itself from a server, and only to what is signed": async () => {
    const signature = second && existsSync(`${second}.sig`) && readFileSync(`${second}.sig`, "utf8").trim();
    if (!signature) return "skipped: no signed newer version given";
    if (second.endsWith(".deb")) return "skipped: the system replaces its packages itself";
    if (windows) system.install(first); // the check before this one has put the newer one there
    const newer = readFileSync(second);
    const name = windows ? "windows-x86_64" : "linux-x86_64";
    const broken = Buffer.from(newer);
    broken[broken.length >> 1] ^= 1;
    const offer = { version: "99.0.0", signature, content: newer };
    const server = createServer((request, answer) => {
      if (request.url !== "/latest.json") return answer.end(offer.content);
      const url = `http://127.0.0.1:${server.address().port}/file`;
      const platforms = { [name]: { signature: offer.signature, url } };
      answer.end(JSON.stringify({ version: offer.version, notes: "- Calmer colours", platforms }));
    });
    await new Promise((done) => server.listen(0, "127.0.0.1", done));
    env.L_AI_UPDATES = `http://127.0.0.1:${server.address().port}/latest.json`;
    const place = join(tmpdir(), "L-Ai.AppImage");
    if (!windows) {
      copyFileSync(first, place); // it is about to be replaced
      system.program = place;
    }
    let app = await open();
    const version = async () => (await api("/state")).version;
    const before = await version();
    const { chat } = await api("/chats", {});
    await api(`/chats/${chat.id}`, { title: "Kept" }, "PATCH");
    const state = async () => (await api("/state")).desktop.update;
    const arrived = (wanted) => until(wanted, async () => (await state()).state === wanted && state(), 90);
    for (const [what, wrong] of [
      ["one changed bit", { content: broken }],
      ["a signature by somebody else", { signature: forged(signature) }],
      ["an old version under a new name", { version: "1.5.0" }],
    ]) {
      const right = { ...offer };
      Object.assign(offer, wrong);
      await api("/desktop", { do: "look" });
      assert.equal((await arrived("found")).version, offer.version);
      await api("/desktop", { do: "install" });
      assert.equal((await arrived("failed")).why, "not_signed", what);
      assert.equal(await version(), before);
      Object.assign(offer, right);
    }
    await api("/desktop", { do: "look" });
    assert.equal((await arrived("found")).notes, "- Calmer colours");
    const old = engines()[0];
    await api("/desktop", { do: "install" });
    await app.ended;
    await until("the newer engine", () => engines().length === 1 && engines()[0] !== old, 60);
    await until("its window", () => system.hasWindow(), 30);
    assert.equal(await until("its version", version), "99.0.0");
    assert.notEqual(before, "99.0.0");
    const { chats } = await api("/state");
    assert.ok(
      chats.some((one) => one.title === "Kept"),
      "a chat is gone",
    );
    console.log(`     ${before} became 99.0.0 by itself`);
    server.close();
    app = undefined;
    await quit();
  },
  "makes a backup, and restores one made on the other system": async () => {
    const app = await open();
    const here = windows ? "windows" : "linux";
    const { chat } = await api("/chats", {});
    await api(`/chats/${chat.id}`, { title: `Made on ${here}` }, "PATCH");
    const made = await api("/backup", {});
    assert.match(made.name, /^L-Ai backup .*\.zip$/);
    copyFileSync(made.path, join(shots, `backup-${here}.zip`)); // to restore on the other system
    chmodSync(join(shots, `backup-${here}.zip`), 0o644); // it was only for its owner
    const other = resolve("tests/fixtures", `backup-${windows ? "linux" : "windows"}.zip`);
    let note = "";
    if (existsSync(other)) {
      const headers = {
        Cookie: `l-ai-8750=${readFileSync(join(data, "session.key"), "utf8")}`,
        Origin: "http://127.0.0.1:8750",
      };
      const looked = await fetch("http://127.0.0.1:8750/api/backup/look", {
        method: "POST",
        headers,
        body: readFileSync(other),
      });
      assert.ok(looked.ok, `looking: ${looked.status} ${await looked.clone().text()}`);
      const { token, counts } = await looked.json();
      const done = await api("/backup/restore", { token, main: "keep" });
      assert.equal(done.added.chats, counts.chats, JSON.stringify(done));
      const { chats } = await api("/state");
      const there = windows ? "linux" : "windows";
      assert.ok(
        chats.some((one) => one.title === `Made on ${there}`),
        `the chat from ${there} is missing`,
      );
      note = `restored ${counts.chats} chats and ${counts.messages} messages from ${there}`;
    } else note = "nothing from the other system to restore yet";
    await quit(app);
    return note;
  },
  "uninstalls and keeps the person's data": async () => {
    if (first.endsWith(".AppImage")) return "skipped: an AppImage is one file";
    system.uninstall();
    await until("the folder to be gone", () => !existsSync(system.program));
    assert.ok(!existsSync(join(system.folder, "engine")), "the engine is still there");
    assert.ok(existsSync(join(data, "session.key")));
  },
};

/** What the computer looked like when a check failed, and then a clean table for the next check. */
function lookAndClear(number) {
  try {
    if (windows) {
      const picture = join(shots, `failed-${number}.png`);
      console.log(
        powershell(
          `Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'l-ai|python|msedgewebview2|setup|updater' } | Select-Object -First 12 | ForEach-Object { ("$($_.ProcessId) $($_.ParentProcessId) $($_.CommandLine)" + " " * 400).Substring(0, 400).Trim() };
          "installed: $((Get-Item '${system.program}' -ErrorAction SilentlyContinue).VersionInfo.FileVersion)";
          Get-NetTCPConnection -State Listen -LocalAddress 127.0.0.1 -ErrorAction SilentlyContinue | ForEach-Object { "listening: $($_.LocalPort) by $($_.OwningProcess)" };
          Add-Type -AssemblyName System.Windows.Forms, System.Drawing;
          $b = [Windows.Forms.SystemInformation]::VirtualScreen;
          $p = New-Object Drawing.Bitmap $b.Width, $b.Height;
          [Drawing.Graphics]::FromImage($p).CopyFromScreen($b.Location, [Drawing.Point]::Empty, $b.Size);
          $p.Save('${picture}')`,
        ),
      );
      powershell("Stop-Process -Name l-ai -Force -ErrorAction SilentlyContinue; exit 0");
    } else {
      console.log(
        run("sh", "-c", "ps -eo pid,ppid,args | grep -i 'l-ai\\|l_ai' | head -12; pkill -x l-ai; true"),
      );
      system.uncover();
    }
  } catch (error) {
    console.log(`(couldn't look: ${error.message})`);
  }
}

let failed = 0;
const only = process.env.L_AI_ONLY; // a part of a name, to try one check alone
for (const [name, check] of Object.entries(checks).filter(([name]) => !only || name.includes(only))) {
  const started = Date.now();
  try {
    const note = await check();
    console.log(`ok     ${name} (${((Date.now() - started) / 1000).toFixed(1)} s)${note ? `: ${note}` : ""}`);
  } catch (error) {
    failed++;
    console.log(`FAILED ${name}\n${error.stack}\n${error.stderr ?? ""}`);
    lookAndClear(failed);
  }
}
process.exit(failed ? 1 : 0);
