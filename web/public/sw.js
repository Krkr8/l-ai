// Stands between the web app on a phone and the computer. All it does is show a page of its own when the computer
// can't be reached. Nothing of the chats is kept here.
const KEPT = "away-2";
const FILES = ["/away.html", "/away.css", "/away.js", "/icon.svg"];
const PATIENCE = 8000;

const keep = () =>
  caches.open(KEPT).then((kept) => kept.addAll(FILES.map((one) => new Request(one, { cache: "reload" }))));

addEventListener("install", (event) => {
  event.waitUntil(keep().then(() => skipWaiting()));
});
addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((all) => Promise.all(all.filter((one) => one !== KEPT).map((one) => caches.delete(one))))
      .then(() => clients.claim()),
  );
});

async function open(event) {
  try {
    const answer = await fetch(event.request, { signal: AbortSignal.timeout(PATIENCE) });
    if (answer.ok) event.waitUntil(keep().catch(() => {})); // a newer L-Ai may bring a newer page for this
    // Tailscale answers in the place of an L-Ai that isn't running. A "no" from L-Ai itself is shown as it is.
    if (answer.ok || answer.type === "opaqueredirect" || answer.status === 403) return answer;
  } catch {
    // It is away.
  }
  return (await caches.match("/away.html")) ?? Response.error();
}

addEventListener("fetch", (event) => {
  const { pathname } = new URL(event.request.url);
  if (event.request.mode === "navigate" && pathname === "/") event.respondWith(open(event));
  else if (FILES.includes(pathname))
    event.respondWith(caches.match(pathname).then((kept) => kept ?? fetch(event.request)));
});
