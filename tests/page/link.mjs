// The program for L-Ai's own way between devices, and a relay on this computer: the tests need no internet.
import { spawn } from "node:child_process";
import { createReadStream, existsSync } from "node:fs";
import { createServer } from "node:http";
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

const phonePage = join(root, "dist-phone");
const KINDS = {
  html: "text/html",
  js: "text/javascript",
  css: "text/css",
  json: "application/json",
  svg: "image/svg+xml",
  wasm: "application/wasm",
  woff2: "font/woff2",
  png: "image/png",
};
const therePhone = there && existsSync(join(phonePage, "index.html"));
if (!therePhone && process.env.L_AI_PHONE_TESTS) throw new Error("the page for phones isn't built");
export const withoutPhone = !therePhone && "needs `node scripts/build-phone.mjs`";

/** The page for phones as the web has it, in a folder like there. */
export async function phoneSite(t) {
  const server = createServer((request, answer) => {
    const path = new URL(request.url, "http://x").pathname
      .replace(/^\/l-ai\//, "")
      .replace(/^$/, "index.html");
    const file = join(phonePage, path);
    if (!request.url.startsWith("/l-ai/") || path.includes("..") || !existsSync(file))
      return answer.writeHead(404).end();
    answer.writeHead(200, { "Content-Type": KINDS[path.split(".").at(-1)] ?? "application/octet-stream" });
    createReadStream(file).pipe(answer);
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  t.after(() => server.close());
  return `http://127.0.0.1:${server.address().port}/l-ai/`;
}
