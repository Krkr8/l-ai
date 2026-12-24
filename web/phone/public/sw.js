// Keeps the pages of L-Ai on the phone, so that it opens at once and also with a slow connection. Nothing of the
// person goes through here: what they ask their computer takes another way.
const KEPT = "l-ai-1";
const VERSIONS = 2;
const FOLDER = new URL("./", location.href).pathname;

addEventListener("install", () => skipWaiting());
addEventListener("activate", (event) => event.waitUntil(clients.claim()));

const partOf = (request) => {
  const { origin, pathname } = new URL(request.url);
  return origin === location.origin && pathname.startsWith(FOLDER)
    ? pathname.slice(FOLDER.length)
    : undefined;
};

/** What has a name of its own for each content, or belongs to one version, never changes. */
const forGood = (part) => /^(\d+\.\d+\.\d+[\w.-]*|assets|link-\w+)\//.test(part);

async function fromHere(request) {
  const cache = await caches.open(KEPT);
  const known = await cache.match(request, { ignoreVary: true });
  if (known) return known;
  const answer = await fetch(request);
  if (answer.ok) {
    await cache.put(request, answer.clone());
    void tidy(cache);
  }
  return answer;
}

/** The page itself as it is on the web. As it was the last time when that takes long. */
async function fresh(request, event) {
  const cache = await caches.open(KEPT);
  const asked = fetch(request, { cache: "no-cache" }).then(async (answer) => {
    if (answer.ok) await cache.put(FOLDER, answer.clone());
    return answer;
  });
  event.waitUntil(asked.catch(() => {}));
  const known = await cache.match(FOLDER);
  if (!known) return asked;
  const late = new Promise((done) => setTimeout(done, 1500, known));
  return Promise.race([asked.catch(() => known), late]);
}

/** Older versions go, newest first in the order they came. */
async function tidy(cache) {
  const all = (await cache.keys()).map((request) => [request, partOf(request) ?? ""]);
  const versions = [...new Set(all.map(([, part]) => part.split("/")[0]).filter((one) => /^\d/.test(one)))];
  const old = versions.slice(0, -VERSIONS);
  await Promise.all(
    all.filter(([, part]) => old.includes(part.split("/")[0])).map(([one]) => cache.delete(one)),
  );
}

addEventListener("fetch", (event) => {
  const { request } = event;
  const part = partOf(request);
  if (request.method !== "GET" || part === undefined) return;
  if (request.mode === "navigate") event.respondWith(fresh(request, event));
  else if (forGood(part)) event.respondWith(fromHere(request));
});
