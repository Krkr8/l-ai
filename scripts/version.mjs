// Keeps the version the same everywhere. `node scripts/version.mjs 1.2.3` sets it, `--check` compares.
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const places = [
  ["package.json", /("version": ")([^"]+)/],
  ["web/package.json", /("version": ")([^"]+)/],
  ["package-lock.json", /^(\{\s+"name": "l-ai",\s+"version": ")([^"]+)/],
  ["package-lock.json", /("": \{\s+"name": "l-ai",\s+"version": ")([^"]+)/],
  ["package-lock.json", /("name": "l-ai-web",\s+"version": ")([^"]+)/],
  ["engine/pyproject.toml", /(name = "l-ai-engine"\nversion = ")([^"]+)/],
  ["engine/uv.lock", /(name = "l-ai-engine"\nversion = ")([^"]+)/],
  ["desktop/Cargo.toml", /(name = "l-ai"\nversion = ")([^"]+)/],
  ["desktop/Cargo.lock", /(name = "l-ai"\nversion = ")([^"]+)/],
  ["link/Cargo.toml", /(name = "l-ai-link"\nversion = ")([^"]+)/],
  ["link/Cargo.lock", /(name = "l-ai-link"\nversion = ")([^"]+)/],
];
const wanted = process.argv[2];
const main = JSON.parse(readFileSync(`${root}package.json`, "utf8")).version;

if (wanted === "--check") {
  let wrong = 0;
  for (const [file, pattern] of places) {
    const found = readFileSync(root + file, "utf8")
      .replaceAll("\r\n", "\n")
      .match(pattern)?.[2];
    if (found !== main) {
      console.error(`${file} says ${found}, package.json says ${main}`);
      wrong++;
    }
  }
  process.exit(wrong ? 1 : 0);
}
if (!/^\d+\.\d+\.\d+(-[\w.]+)?$/.test(wanted ?? "")) throw new Error("Usage: node scripts/version.mjs 1.2.3");
for (const [file, pattern] of places) {
  const text = readFileSync(root + file, "utf8").replaceAll("\r\n", "\n");
  if (!pattern.test(text)) throw new Error(`No version found in ${file}`);
  writeFileSync(root + file, text.replace(pattern, `$1${wanted}`));
}
console.log(`Now at ${wanted}`);
