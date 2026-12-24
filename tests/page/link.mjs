// The program for L-Ai's own way between devices, and a relay on this computer: the tests need no internet.
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { createInterface } from "node:readline";
import { root } from "./world.mjs";

const exe = process.platform === "win32" ? ".exe" : "";
const built = join(root, "link", "target", "debug");
const relay = join(built, "examples", `relay${exe}`);
export const link = join(built, `l-ai-link${exe}`);

const there = existsSync(link) && existsSync(relay);
if (!there && process.env.GITHUB_ACTIONS) throw new Error("the program or the relay isn't built");
/** Why its tests are skipped, if they are. */
export const without = !there && "needs `cargo build --bins --examples` in link/";

export async function ownRelay(t) {
  const running = spawn(relay, [], { stdio: ["ignore", "pipe", "ignore"] });
  t.after(() => running.kill("SIGKILL"));
  return new Promise((done) => createInterface({ input: running.stdout }).once("line", done));
}
