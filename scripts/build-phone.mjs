// Builds what a phone opens from the web into dist-phone: a small page that connects to the person's computer, the
// program for that, and L-Ai's page of this version in a folder of its own. The public page about L-Ai as a client goes
// along. Needs `cargo` with the target wasm32-unknown-unknown and `wasm-bindgen` of the version in link/Cargo.lock.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { copyFileSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const web = join(root, "web");
const out = join(root, "dist-phone");
const { version } = JSON.parse(readFileSync(join(root, "package.json"), "utf8"));
const run = (cwd, env, ...parts) =>
  execFileSync(parts[0], parts.slice(1), {
    cwd,
    env: { ...process.env, ...env },
    stdio: "inherit",
    shell: process.platform === "win32",
  });

const locked = readFileSync(join(root, "link", "Cargo.lock"), "utf8").match(
  /name = "wasm-bindgen"\r?\nversion = "([^"]+)/,
)[1];
const tool = process.env.WASM_BINDGEN ?? "wasm-bindgen";
const has = execFileSync(tool, ["--version"], { encoding: "utf8" }).trim().split(" ").at(-1);
if (has !== locked) throw new Error(`wasm-bindgen ${locked} is needed, this is ${has}`);

// 1. The program that talks to the computer.
const target = process.env.L_AI_WASM_TARGET ?? join(root, "link", "target", "wasm");
const work = join(target, "bound");
const flags = { RUSTFLAGS: '--cfg getrandom_backend="wasm_js"' };
run(
  join(root, "link"),
  flags,
  "cargo",
  "build",
  "--lib",
  "--locked",
  "--profile",
  "phone",
  "--target",
  "wasm32-unknown-unknown",
  "--target-dir",
  target,
);
rmSync(work, { recursive: true, force: true });
run(
  root,
  {},
  tool,
  "--target",
  "web",
  "--no-typescript",
  "--remove-name-section",
  "--remove-producers-section",
  "--out-dir",
  work,
  join(target, "wasm32-unknown-unknown", "phone", "l_ai_link.wasm"),
);
const parts = ["l_ai_link.js", "l_ai_link_bg.wasm"];
const mark = createHash("sha256");
for (const part of parts) mark.update(readFileSync(join(work, part)));
const link = `link-${mark.digest("hex").slice(0, 10)}`;

// 2. The page that connects.
run(
  web,
  { VITE_LINK: `./${link}/${parts[0]}` },
  "npx",
  "vite",
  "build",
  "--config",
  "vite.phone.config.ts",
  "--logLevel",
  "warn",
);
mkdirSync(join(out, link));
for (const part of parts) copyFileSync(join(work, part), join(out, link, part));

// 3. L-Ai's page of this version. It is opened by the other one, so all it needs to say is what belongs to it.
const page = join(out, version);
run(web, {}, "npx", "vite", "build", "--base", "./", "--emptyOutDir", "--outDir", page, "--logLevel", "warn");
const html = readFileSync(join(page, "index.html"), "utf8");
const script = html.match(/<script[^>]+src="\.\/([^"]+)"/)[1];
const styles = [...html.matchAll(/<link rel="stylesheet"[^>]+href="\.\/([^"]+)"/g)].map((one) => one[1]);
writeFileSync(join(page, "page.json"), JSON.stringify({ script, styles }));
// These are for when the computer itself sends the page.
for (const name of [
  "index.html",
  "away.html",
  "away.css",
  "away.js",
  "enter.js",
  "sw.js",
  "manifest.webmanifest",
])
  rmSync(join(page, name), { force: true });
// 4. What L-Ai says about itself to the places where people sign in to their connectors: see signing.py in the engine.
copyFileSync(join(root, "docs", "client.json"), join(out, "client.json"));
console.log(`The page for phones is ready in ${out}`);
