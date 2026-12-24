// Puts the files of a release together: the installers, what installed copies ask for, and the checksums.
//
//   node scripts/release.mjs <folder with the packages> <empty folder for the release>
import { createHash } from "node:crypto";
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { basename, join } from "node:path";
import { fileURLToPath } from "node:url";

const [from, to] = process.argv.slice(2);
if (!from || !to)
  throw new Error("Usage: node scripts/release.mjs <folder with the packages> <empty folder>");
const root = fileURLToPath(new URL("..", import.meta.url));
const { version } = JSON.parse(readFileSync(join(root, "package.json"), "utf8"));
const page = `https://github.com/Krkr8/l-ai/releases/download/v${version}`;

const all = readdirSync(from, { recursive: true }).map((name) => join(from, name));
const names = {
  windows: `L-Ai_${version}_x64-setup.exe`,
  appimage: `L-Ai_${version}_amd64.AppImage`,
  deb: `L-Ai_${version}_amd64.deb`,
};
const find = (name) => {
  const found = all.filter((path) => basename(path) === name);
  if (found.length !== 1) throw new Error(`${found.length} files are called ${name} in ${from}`);
  return found[0];
};

/** What is new, as it stands in the changelog. L-Ai shows it before it installs the version. */
function news() {
  const text = readFileSync(join(root, "CHANGELOG.md"), "utf8").replaceAll("\r\n", "\n");
  const part = text.split(/^## /m).find((one) => one.startsWith(`[${version}]`));
  if (!part) throw new Error(`CHANGELOG.md says nothing about ${version}`);
  return part
    .slice(part.indexOf("\n"))
    .replace(/^\[[^\]]+\]: \S+$/gm, "") // the links at the end of the file
    .trim();
}

mkdirSync(to, { recursive: true });
if (readdirSync(to).length) throw new Error(`${to} isn't empty`);
for (const name of Object.values(names)) cpSync(find(name), join(to, name));
const phone = `L-Ai_${version}_phone.tar.gz`; // for the workflow "Phone page"
cpSync(find(phone), join(to, phone));

const platform = (name) => {
  const signature = `${find(name)}.sig`;
  if (!existsSync(signature)) throw new Error(`${name} isn't signed`);
  return { signature: readFileSync(signature, "utf8").trim(), url: `${page}/${name}` };
};
const latest = {
  version,
  notes: news(),
  pub_date: new Date().toISOString(),
  platforms: { "windows-x86_64": platform(names.windows), "linux-x86_64": platform(names.appimage) },
};
writeFileSync(join(to, "latest.json"), `${JSON.stringify(latest, null, 2)}\n`);

const sums = readdirSync(to)
  .sort()
  .map(
    (name) =>
      `${createHash("sha256")
        .update(readFileSync(join(to, name)))
        .digest("hex")}  ${name}\n`,
  );
writeFileSync(join(to, "SHA256SUMS"), sums.join(""));
writeFileSync(
  `${to}.md`,
  `${news()}\n\n## Which file?\n\n- **Windows:** \`${names.windows}\`\n- **Linux:** \`${names.appimage}\`\n- **Ubuntu and Debian:** \`${names.deb}\`\n\n[How to install](https://github.com/Krkr8/l-ai/blob/v${version}/docs/install.md)\n`,
);
console.log(sums.join(""));
