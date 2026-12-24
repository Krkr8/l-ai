// L-Ai on a simulated iPhone: starts a computer with L-Ai, a relay and the page, and lets the iPhone use them.
// Only on a Mac with Xcode and XcodeGen: `node tests/iphone/run.mjs`. Pictures land in test-results/iphone.
import { execFileSync, spawn } from "node:child_process";
import { copyFileSync, mkdirSync, readFileSync, rmSync } from "node:fs";
import { createServer } from "node:http";
import { join } from "node:path";
import { link, ownRelay, phoneSite, withoutPhone } from "../page/link.mjs";
import { root, world } from "../page/world.mjs";

if (withoutPhone) throw new Error(withoutPhone);
const ending = [];
const t = { after: (what) => ending.push(what) };
const run = (...parts) =>
  execFileSync(parts[0], parts.slice(1), { stdio: "inherit", cwd: join(root, "tests/iphone") });
const out = join(root, "test-results", "iphone");
const bundle = join(out, "result.xcresult");
rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });

let code = 1;
try {
  const [relay, site] = await Promise.all([ownRelay(t), phoneSite(t)]);
  const pc = await world(t, { model: "echo", chats: [2, 2], env: { L_AI_LINK: link } });
  const ask = (values) =>
    pc.page.evaluate(
      (body) => fetch("/api/link", { method: "POST", body: JSON.stringify(body) }).then((one) => one.json()),
      values,
    );
  await ask({ do: "relay", relay });
  // Each test asks here for an address with a new code: one works only once, and not for long.
  const codes = createServer(async (_, answer) => answer.end(`${site}#${(await ask({ do: "code" })).code}`));
  await new Promise((ready) => codes.listen(0, "127.0.0.1", ready));
  ending.push(() => codes.close());
  const at = `http://127.0.0.1:${codes.address().port}/`;

  const { devices } = JSON.parse(
    execFileSync("xcrun", ["simctl", "list", "devices", "available", "-j"], { encoding: "utf8" }),
  );
  const phones = Object.entries(devices)
    .filter(([system]) => system.includes("iOS"))
    .sort(([a], [b]) => a.localeCompare(b, "en", { numeric: true }))
    .flatMap(([system, all]) =>
      all.filter((one) => one.name.startsWith("iPhone")).map((one) => ({ ...one, system })),
    );
  const phone =
    phones
      .filter((one) => one.system === phones.at(-1).system)
      .find((one) => /^iPhone \d+$/.test(one.name)) ?? phones.at(-1);
  console.log(`${phone.name}, ${phone.system.split(".").at(-1)}`);
  run("xcrun", "simctl", "bootstatus", phone.udid, "-b"); // a new one needs a while before it reacts quickly
  run("xcodegen", "generate");
  code = await new Promise((done) =>
    spawn(
      "xcodebuild",
      [
        "test",
        "-project",
        "Phone.xcodeproj",
        "-scheme",
        "Tests",
        "-destination",
        `id=${phone.udid}`,
        "-resultBundlePath",
        bundle,
        `L_AI_AT=${at}`,
      ],
      { stdio: "inherit", cwd: join(root, "tests/iphone") },
    ).once("exit", done),
  );
  // Only the test's own pictures and the video, with names one can read.
  const all = join(out, "all");
  const pictures = join(out, "pictures");
  run("xcrun", "xcresulttool", "export", "attachments", "--path", bundle, "--output-path", all);
  mkdirSync(pictures);
  for (const { attachments } of JSON.parse(readFileSync(join(all, "manifest.json"), "utf8")))
    for (const one of attachments) {
      const name = one.suggestedHumanReadableName ?? one.exportedFileName;
      if (/^(s?\d |missing|share)|\.mp4$/.test(name))
        copyFileSync(join(all, one.exportedFileName), join(pictures, name.replaceAll("/", "-")));
    }
} finally {
  for (const one of ending.reverse()) await one();
}
process.exit(code);
