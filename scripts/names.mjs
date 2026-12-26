// Finds files whose names are the same for Windows and macOS. Both don't tell capital letters apart, so of
// `Box.tsx` and `box.ts` an import gets whichever comes first there. Linux, where the tests run, wouldn't notice.
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const cwd = fileURLToPath(new URL("..", import.meta.url));
const list = ["ls-files", "-z", "--cached", "--others", "--exclude-standard"];
const files = execFileSync("git", list, { cwd, encoding: "utf8" }).split("\0").filter(Boolean);

const seen = new Map();
let same = 0;
for (const file of files) {
  const name = file.replace(/(?<=[^/])\.[^./]*$/, ""); // an import leaves the ending out
  const before = seen.get(name.toLowerCase());
  if (before && before.name !== name) {
    console.log(`${before.file} and ${file} have the same name on Windows and macOS`);
    same += 1;
  }
  seen.set(name.toLowerCase(), { name, file });
}
process.exit(same ? 1 : 0);
