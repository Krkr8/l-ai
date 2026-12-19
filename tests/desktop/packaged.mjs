// Tests the packaged app the way a person meets it: install, open, open again, quit, kill, update, uninstall.
//
//   Windows:  node tests/desktop/packaged.mjs <older-setup.exe> <newer-setup.exe>
//   Linux:    node tests/desktop/packaged.mjs <older.deb> <newer.deb>      (as root, with a display)
//   Linux:    node tests/desktop/packaged.mjs <app.AppImage>
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";

const windows = process.platform === "win32";
const [first, second] = process.argv.slice(2).map((path) => resolve(path));
const shots = resolve("test-results");
mkdirSync(shots, { recursive: true });
const VERSION = /L-Ai \d+\.\d+\.\d+/; // it stands in Settings
const data = mkdtempSync(join(tmpdir(), "l-ai-data-"));
const env = { ...process.env, L_AI_DATA: data };
const run = (program, ...rest) =>
  execFileSync(program, rest, { encoding: "utf8", env, stdio: ["ignore", "pipe", "pipe"] }).trim();
const powershell = (script) => run("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script);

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

const system = windows
  ? {
      folder: join(process.env.LOCALAPPDATA, "L-Ai"),
      program: join(process.env.LOCALAPPDATA, "L-Ai", "l-ai.exe"),
      install: (file) => run(file, "/S"),
      uninstall: () => run(join(process.env.LOCALAPPDATA, "L-Ai", "uninstall.exe"), "/S"),
      close: (app) => powershell(`(Get-Process -Id ${app.pid}).CloseMainWindow()`),
      hasWindow: (app) => Number(powershell(`(Get-Process -Id ${app.pid}).MainWindowHandle`)) > 0,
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
      program: second || first.endsWith(".deb") ? "/usr/bin/l-ai" : first,
      folder: "/usr/lib/L-Ai",
      install: (file) => first.endsWith(".deb") && run("dpkg", "-i", file),
      uninstall: () => first.endsWith(".deb") && run("dpkg", "-r", run("dpkg-deb", "-f", first, "Package")),
      close: () => run("wmctrl", "-F", "-c", "L-Ai"),
      hasWindow: () => run("wmctrl", "-l").includes("L-Ai"),
      cover: () => {
        system.covers.push(spawn("xterm", ["-T", "cover"], { stdio: "ignore", env }));
      },
      uncover: () => {
        for (const cover of system.covers.splice(0)) cover.kill();
      },
      inFront: () => run("xdotool", "getactivewindow", "getwindowname") === "L-Ai",
    };

const open = async () => {
  const app = spawn(system.program, [], { env, stdio: "ignore" });
  app.ended = new Promise((done) => app.on("exit", (code) => done(code ?? "killed")));
  await until("the window", () => system.hasWindow(app));
  await until("one engine", () => engines().length === 1);
  return app;
};
const gone = () => until("no engine left", () => engines().length === 0, 5);

/** Opens the app under a driver that can read the page, and returns what it says. */
async function read(name) {
  if (windows) {
    const { chromium } = await import("playwright");
    const app = spawn(system.program, [], {
      env: { ...env, WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: "--remote-debugging-port=9333" },
      stdio: "ignore",
    });
    const browser = await until("a way to look into the window", () =>
      chromium.connectOverCDP("http://127.0.0.1:9333"),
    );
    const page = await until("the page", () =>
      browser
        .contexts()
        .flatMap((context) => context.pages())
        .find((found) => found.url().startsWith("http://127.0.0.1")),
    );
    await page.getByRole("heading", { name: "L-Ai" }).waitFor();
    await page.getByLabel("Message", { exact: true }).waitFor();
    await page.screenshot({ path: join(shots, `${name}-start.png`) });
    await page.evaluate(() => (location.hash = "#/settings"));
    await page.getByText(VERSION).waitFor();
    const text = await page.locator("body").innerText();
    await page.screenshot({ path: join(shots, `${name}.png`) });
    const ended = new Promise((done) => app.on("exit", done));
    system.close(app);
    await ended;
    return text;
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
    const text = await until("the page", async () => {
      const found = await ask("POST", `${here}/execute/sync`, {
        script: "location.hash = '#/settings'; return document.body.innerText",
        args: [],
      });
      return typeof found === "string" && VERSION.test(found) && found;
    });
    writeFileSync(join(shots, `${name}.png`), Buffer.from(await ask("GET", `${here}/screenshot`), "base64"));
    await ask("DELETE", here);
    return text;
  } finally {
    driver.kill();
  }
}

const checks = {
  "installs without asking anything": async () => {
    system.install(first);
    assert.ok(existsSync(system.program));
  },
  "opens and shows the page": async () => {
    const text = await read("page");
    assert.match(text, VERSION);
    await gone();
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
    system.close(app);
    await app.ended;
  },
  "quitting leaves nothing behind": async () => {
    const app = await open();
    system.close(app);
    assert.equal(await app.ended, 0);
    await gone();
  },
  "killing it by force leaves nothing behind": async () => {
    const app = await open();
    app.kill("SIGKILL");
    await app.ended;
    await gone();
  },
  "a newer version replaces the engine of a running older one": async () => {
    if (!second) return "skipped: only one version given";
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
      system.close();
    }
    await gone();
    const after = await read("after-update");
    assert.notEqual(before, after);
    console.log(`     ${before.match(VERSION)[0]} became ${after.match(VERSION)[0]}`);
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
          `Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'l-ai|python|msedgewebview2' } | Select-Object -First 12 | ForEach-Object { ("$($_.ProcessId) $($_.ParentProcessId) $($_.CommandLine)" + " " * 400).Substring(0, 400).Trim() };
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
for (const [name, check] of Object.entries(checks)) {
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
