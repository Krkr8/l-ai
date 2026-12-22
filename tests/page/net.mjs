// A pretend Tailscale: the command that the engine asks, and the network behind it with the person's other devices.
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import http from "node:http";
import https from "node:https";
import net from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { chromium, devices, webkit } from "playwright";
import { python, root } from "./world.mjs";

export const HOST = "kim-pc.tail0000.ts.net";
export const ADDRESS = `https://${HOST}`;

const listening = (server) =>
  new Promise((done) => server.listen(0, "127.0.0.1", () => done(server.address().port)));

/** A certificate for the names in the pretend network. Nobody but these tests trusts it. */
function certificate(folder) {
  const [key, cert] = [join(folder, "key.pem"), join(folder, "cert.pem")];
  const names = `subjectAltName=DNS:${HOST}`;
  execFileSync(
    "openssl",
    ["req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "30",
      "-subj", "/CN=test", "-addext", names, "-keyout", key, "-out", cert],
    { stdio: "pipe" },
  ); // biome-ignore format: one line for each thought
  return { key: readFileSync(key), cert: readFileSync(cert) };
}

/**
 * Ends with the test. `env` belongs to the engine whose Tailscale this is, and `user` is who the devices say they are.
 * While it is `asleep`, nothing answers, and nothing refuses either.
 */
export async function tailnet(test, changes = {}) {
  const folder = mkdtempSync(join(tmpdir(), "l-ai-net-"));
  const file = join(folder, "tailscale.json");
  const command = execFileSync(
    python,
    ["-c", "import sys, pathlib; sys.path.insert(0, sys.argv[1]); import fake_tailscale; print(fake_tailscale.command(pathlib.Path(sys.argv[2])))",
      join(root, "tests/fakes"), folder],
    { encoding: "utf8" },
  ).trim(); // biome-ignore format: one line for each thought
  const it = {
    env: { L_AI_TAILSCALE: command },
    user: "kim@example.com",
    asleep: false,
    set: (what) => {
      writeFileSync(`${file}.new`, JSON.stringify({ ...it.read(), ...what }));
      renameSync(`${file}.new`, file); // in one go: the engine reads it at any time
    },
    read: () => JSON.parse(readFileSync(file, "utf8")),
  };
  writeFileSync(file, JSON.stringify(changes));

  /** What Tailscale Serve does on the computer: it says who asks, and passes it on to where it was told to. */
  const serve = (request, response) => {
    if (it.asleep) return;
    const { serve = {} } = it.read();
    const host = request.headers.host ?? "";
    const target = serve.Web?.[host.includes(":") ? host : `${host}:443`]?.Handlers["/"].Proxy;
    if (!target) return response.writeHead(404).end();
    const headers = Object.fromEntries(
      Object.entries(request.headers).filter(([name]) => !name.startsWith("tailscale-")),
    );
    const onward = http.request(
      `${target}${request.url}`,
      { method: request.method, headers: { ...headers, "Tailscale-User-Login": it.user } },
      (answer) => {
        response.writeHead(answer.statusCode, answer.headers);
        answer.pipe(response);
      },
    );
    onward.on("error", () => (response.headersSent ? response.destroy() : response.writeHead(502).end()));
    response.on("close", () => onward.destroy());
    request.pipe(onward);
  };
  const connections = new Set();
  const keep = (socket) => {
    connections.add(socket);
    socket.on("close", () => connections.delete(socket));
    socket.on("error", () => {});
  };
  const computer = https.createServer(certificate(folder), serve);
  const plain = http.createServer(serve); // for an engine, which would want a real certificate
  // What a device asks for goes through this. It knows one computer and nothing else in the world.
  const way = http.createServer((_, response) => response.writeHead(502).end());
  const [inside, open, through] = await Promise.all([computer, plain, way].map(listening));
  way.on("connect", (request, socket) => {
    keep(socket);
    if (request.url !== `${HOST}:443`) return socket.end("HTTP/1.1 502 Bad Gateway\r\n\r\n");
    const there = net.connect(inside, "127.0.0.1", () => {
      socket.write("HTTP/1.1 200 Connection established\r\n\r\n");
      there.pipe(socket).pipe(there);
    });
    keep(there);
  });
  it.way = `http://127.0.0.1:${open}`;
  it.proxy = { server: `http://127.0.0.1:${through}` };
  /** As when a phone is locked or leaves the network: every connection is gone at once. */
  it.cut = () => {
    for (const socket of connections) socket.destroy();
  };
  test.after(() => {
    it.asleep = true;
    it.cut();
    for (const one of [computer, plain, way]) {
      one.closeAllConnections();
      one.close();
    }
    rmSync(folder, { recursive: true, force: true });
  });
  return it;
}

/** An iPhone in the pretend network, with L-Ai open. */
export async function iphone(
  test,
  network,
  { device = "iPhone 15", path = "", watch = (page) => page, ...more } = {},
) {
  const name = process.env.L_AI_BROWSER ?? "chromium";
  const browser = await { chromium, webkit }[name].launch({
    headless: !process.env.L_AI_SHOW,
    // Without this, Chromium keeps a service worker away from a certificate it doesn't know.
    args: name === "chromium" ? ["--ignore-certificate-errors"] : [],
  });
  test.after(() => browser.close());
  const { defaultBrowserType: _, ...phone } = devices[device];
  const context = await browser.newContext({
    ...phone,
    proxy: network.proxy,
    ignoreHTTPSErrors: true,
    ...more,
  });
  context.setDefaultTimeout(10_000);
  const page = watch(await context.newPage());
  await page.goto(ADDRESS + path);
  return { browser, context, page };
}
