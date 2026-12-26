// Runs every fast check, side by side, and shows the output of those that fail.
// `node scripts/check.mjs engine web` runs only some parts.
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const uv = ["uv", "run", "--directory", "engine"];
const cargoIn =
  (folder) =>
  (...parts) => ["cargo", ...parts, "--manifest-path", `${folder}/Cargo.toml`];
const cargo = cargoIn("desktop");
const cargoLink = cargoIn("link");
const checks = {
  repo: {
    versions: ["node", "scripts/version.mjs", "--check"],
    "names of files": ["node", "scripts/names.mjs"],
    "style of web and scripts": ["npx", "biome", "ci", "--error-on-warnings", "."],
    secrets: ["gitleaks", "git", "--no-banner", "--redact", "."],
  },
  web: {
    "web types": ["npx", "tsc", "-p", "web"],
    "web tests": ["npm", "test", "-w", "web"],
  },
  engine: {
    "engine format": [...uv, "ruff", "format", "--check", "."],
    "engine style": [...uv, "ruff", "check", "."],
    "engine types": [...uv, "mypy"],
    "engine types for the other system": [
      ...uv,
      "mypy",
      "--cache-dir=.mypy_cache/other",
      `--platform=${process.platform === "win32" ? "linux" : "win32"}`,
    ],
    "engine tests": [...uv, "pytest"],
  },
  desktop: {
    "desktop format": cargo("fmt", "--check"),
    "desktop style": cargo("clippy", "--all-targets", "--locked", "--", "-D", "warnings"),
    "desktop tests": cargo("test", "--locked"),
  },
  link: {
    "link format": cargoLink("fmt", "--check"),
    "link style": cargoLink("clippy", "--all-targets", "--locked", "--", "-D", "warnings"),
    "link tests": cargoLink("test", "--locked"),
  },
};

// Tauri wants the packaged engine to be there, also for checks that don't use it.
const engine = `${root}desktop/resources/engine`;
if (!existsSync(engine)) {
  mkdirSync(engine, { recursive: true });
  writeFileSync(`${engine}/VERSION`, "unpackaged");
}

const chosen = process.argv.slice(2);
const list = Object.entries(checks)
  .filter(([part]) => !chosen.length || chosen.includes(part))
  .flatMap(([, named]) => Object.entries(named));
const windows = process.platform === "win32";

// cargo puts its arguments after `--` last, so the manifest path has to come before it.
const ordered = (parts) => {
  const at = parts.indexOf("--");
  const path = parts.indexOf("--manifest-path");
  if (at < 0 || path < at) return parts;
  return [...parts.slice(0, at), ...parts.slice(path), ...parts.slice(at, path)];
};

/** Not everybody needs everything. On GitHub all of it has to be there. */
const there = (...parts) =>
  spawnSync(parts[0], [...parts.slice(1), "--version"], { shell: windows }).status === 0;
const optional = [["gitleaks"], ["cargo", "fmt"], ["cargo", "clippy"], ["cargo"]].filter(
  (one) => !there(...one),
);
/** What a check needs and isn't there, such as `cargo clippy`, which some systems have in a package of its own. */
const missing = (parts) =>
  process.env.CI ? undefined : optional.find((one) => one.every((word, at) => parts[at] === word))?.join(" ");

const results = await Promise.all(
  list.map(([name, parts]) => {
    const [program, ...rest] = ordered(parts);
    const lacks = missing(parts);
    if (lacks) {
      console.log(`- ${name}: skipped, ${lacks} isn't installed (GitHub runs it)`);
      return true;
    }
    return new Promise((done) => {
      const started = Date.now();
      let output = "";
      const run = spawn(program, rest, { cwd: root, shell: windows });
      run.stdout.on("data", (part) => (output += part));
      run.stderr.on("data", (part) => (output += part));
      run.on("error", (error) => (output += error.message));
      run.on("close", (code) => {
        const seconds = ((Date.now() - started) / 1000).toFixed(1);
        console.log(`${code === 0 ? "ok    " : "FAILED"} ${name} (${seconds} s)`);
        if (code !== 0) console.log(output);
        done(code === 0);
      });
    });
  }),
);
process.exit(results.every(Boolean) ? 0 : 1);
