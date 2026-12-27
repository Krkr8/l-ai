/**
 * L-Ai on a phone, without Tailscale. This page has nothing of the person in it. It connects to their computer with
 * the key that this device keeps, asks which version of L-Ai runs there, and opens the page of that version.
 */
import { type Far, readCode } from "./code";
import { type Ask, load, newKey, reach } from "./far";
import { ar, de, en } from "./words";
import "./phone.css";

type Kept = Far & {
  key: string;
  /** The secret part of the code that was used, to know it again: the Home Screen opens the same address each time. */
  code: string;
  /** The version that was there last, so that its page can be fetched ahead. */
  version?: string;
};
type Look = { language?: string; dark?: boolean; colours?: Record<string, string> };
type State = {
  version: string;
  settings: { style: string; mode: string; language: string; welcomed: boolean };
};
type Page = { script: string; styles: string[] };

const PLACE = "l-ai-link";
const TRIED = "l-ai-codes";
const PATIENCE = 20_000;
const AGAIN = 5000;
const NOT_LET_IN = "not let in";

const read = <T>(name: string): T | undefined => {
  try {
    return JSON.parse(localStorage.getItem(name) ?? "null") ?? undefined;
  } catch {
    return undefined;
  }
};
const keep = (what: Kept) => localStorage.setItem(PLACE, JSON.stringify(what));
/**
 * The icon on the Home Screen opens with the code it was made with, also after another one was entered. So as soon as
 * this device knows its computer, no earlier code is tried again by itself.
 */
const tried = () => read<string[]>(TRIED) ?? [];
const dontTry = (code?: string) => {
  if (code && !tried().includes(code)) localStorage.setItem(TRIED, JSON.stringify([...tried(), code]));
};

const look = read<Look>("look") ?? {};
const root = document.documentElement;
const spoken = (look.language ?? navigator.language).slice(0, 2);
const words = spoken === "ar" ? ar : spoken === "de" ? de : en;
root.lang = words === en ? "en" : spoken;
root.dir = words === ar ? "rtl" : "ltr";
const main = document.getElementById("phone") as HTMLElement;
// The colours that L-Ai had here last. The phone may have become dark since then.
const colours = look.colours ?? {};
if (
  look.dark === matchMedia("(prefers-color-scheme: dark)").matches ||
  colours["color-scheme"] !== "light dark"
)
  for (const [name, value] of Object.entries(colours)) main.style.setProperty(name, value);
document.body.style.background = getComputedStyle(main).backgroundColor;

// --- what is shown

type Child = Node | string | undefined;
function make<K extends keyof HTMLElementTagNameMap>(
  name: K,
  about: Partial<HTMLElementTagNameMap[K]> = {},
  ...inside: Child[]
): HTMLElementTagNameMap[K] {
  const one = Object.assign(document.createElement(name), about);
  one.append(...inside.filter((child) => child !== undefined));
  return one;
}

const mark = () => {
  const holder = make("div", { className: "mark" });
  holder.innerHTML = `<svg viewBox="0 0 64 72" height="44" aria-hidden="true"><path d="M10 10V62"/><path class="foot" d="M32 62H54"/></svg>`;
  return holder;
};
const show = (...what: Child[]) => main.replaceChildren(mark(), ...what.filter((one) => one !== undefined));
const button = (text: string, onclick: () => void, className = "") =>
  make("button", { type: "button", className, onclick }, text);

let telling: ReturnType<typeof setTimeout> | undefined;
/** Only the mark at first: mostly it is quicker than anybody could read. */
function connecting() {
  clearTimeout(telling);
  const text = make("p", { className: "soft" });
  show(text);
  telling = setTimeout(() => {
    text.textContent = words.connecting;
  }, 1500);
}

function askForCode(problem?: string, title = words.paste, why = words.paste_how) {
  clearTimeout(telling);
  const field = make("input", {
    autocapitalize: "none",
    autocomplete: "off",
    spellcheck: false,
    dir: "ltr",
    id: "code",
  });
  const trouble = make("p", { className: "trouble" }, problem);
  trouble.setAttribute("role", "alert");
  const form = make(
    "form",
    {
      onsubmit: (event) => {
        event.preventDefault();
        if (!readCode(field.value)) trouble.textContent = words.not_a_code;
        else void pair(field.value);
      },
    },
    make("label", { htmlFor: "code" }, words.code),
    field,
    make("button", { type: "submit", className: "first" }, words.connect),
  );
  show(make("h1", {}, title), make("p", {}, why), form, trouble);
}

/** In Safari itself the iPhone forgets what a page keeps after a week, and the browser takes a part of the screen. */
function offerHomeScreen(code: string) {
  const copy = button(words.copy, () => {
    void navigator.clipboard.writeText(code).then(() => {
      copy.textContent = words.copied;
    });
  });
  show(
    make("h1", {}, words.keep),
    make("p", {}, words.keep_why),
    make(
      "ol",
      {},
      make("li", {}, words.keep_share),
      make("li", {}, words.keep_add),
      make("li", {}, words.keep_open),
    ),
    make(
      "div",
      { className: "buttons" },
      button(words.keep_here, () => void pair(code)),
    ),
    make("p", { className: "soft" }, words.keep_there),
    make("div", { className: "buttons" }, copy),
  );
}

let trying: ReturnType<typeof setTimeout> | undefined;
function away(kept: Kept) {
  clearTimeout(telling);
  show(
    make("h1", {}, words.away),
    make("p", {}, words.away_why),
    make(
      "div",
      { className: "buttons" },
      button(words.again, () => void open(kept), "first"),
    ),
    make("p", { className: "soft" }, words.told),
    make(
      "div",
      { className: "buttons" },
      button(words.other, () => stopTrying() && askForCode(), "quiet"),
    ),
  );
  stopTrying();
  trying = setTimeout(() => void open(kept, true), AGAIN);
}
const stopTrying = () => {
  clearTimeout(trying);
  return true;
};

// --- what is done

const ofDevice = () => {
  const { userAgent } = navigator;
  if (/iPhone/.test(userAgent)) return "iPhone";
  if (/iPad/.test(userAgent) || (/Macintosh/.test(userAgent) && navigator.maxTouchPoints > 1)) return "iPad";
  if (/Android/.test(userAgent)) return "Android";
  return "Browser";
};
const onHomeScreen = () =>
  matchMedia("(display-mode: standalone)").matches ||
  ("standalone" in navigator && navigator.standalone === true);
/** So that the next page of L-Ai begins at its own start, and the code isn't in the way. */
const withoutCode = () => history.replaceState(null, "", location.pathname + location.search);

/** From the program or the engine on the computer: this device isn't on its list. */
const refused = (problem: unknown) => String(problem).includes(NOT_LET_IN);

async function pair(text: string) {
  const code = readCode(text);
  if (!code) return askForCode(words.not_a_code);
  stopTrying();
  connecting();
  const key = await newKey();
  try {
    const ask = await reach(key, code.far);
    const answer = await ask("/api/link/join", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: code.secret, name: ofDevice() }),
      signal: AbortSignal.timeout(PATIENCE),
    });
    if (!answer.ok) return askForCode(words.used);
    const kept = { ...code.far, key, code: code.secret };
    keep(kept);
    dontTry(readCode(location.hash.slice(1))?.secret);
    withoutCode();
    await open(kept, false, ask);
  } catch (problem) {
    console.warn(problem);
    askForCode(refused(problem) ? words.used : `${words.away}. ${words.away_why}`);
  }
}

async function open(kept: Kept, quietly = false, reached?: Ask) {
  stopTrying();
  if (!quietly) connecting();
  if (kept.version) void ahead(kept.version);
  let answer: Response;
  let ask: Ask;
  let state: State;
  try {
    ask = reached ?? (await reach(kept.key, kept));
    answer = await ask("/api/state", { signal: AbortSignal.timeout(PATIENCE) });
    if (!answer.ok)
      throw new Error(answer.status === 403 ? NOT_LET_IN : `the computer said ${answer.status}`);
    state = await answer.clone().json();
  } catch (problem) {
    console.warn(problem);
    return refused(problem) ? askForCode(undefined, words.removed, words.removed_why) : away(kept);
  }
  const { version, settings } = state;
  if (version !== kept.version) keep({ ...kept, version });
  const page = await about(version);
  if (!page) {
    clearTimeout(telling);
    const again = button(words.again, () => void open(kept), "first");
    show(make("h1", {}, words.newer), make("p", {}, words.newer_why.replace("{version}", version)), again);
    return;
  }
  // The state was asked for already. The first who wants it gets this one.
  let first: Response | undefined = answer;
  window.farAway = async (path, how) => {
    if (path === "/api/state" && first) {
      const found = first;
      first = undefined;
      return found;
    }
    return ask(path, how);
  };
  Object.assign(root.dataset, { style: settings.style, mode: settings.mode, language: settings.language });
  if (!settings.welcomed) root.dataset.first = "yes";
  await Promise.all(page.styles.map((one) => addStyle(`./${version}/${one}`)));
  clearTimeout(telling);
  await import(/* @vite-ignore */ new URL(`./${version}/${page.script}`, document.baseURI).href);
  main.remove();
  document.body.style.background = "";
}

const pages = new Map<string, Promise<Page | undefined>>();
/** What the page of a version is made of. Nothing when there is none here. */
function about(version: string): Promise<Page | undefined> {
  const known = pages.get(version);
  if (known) return known;
  const found = fetch(`./${encodeURIComponent(version)}/page.json`).then((answer) =>
    answer.ok ? (answer.json() as Promise<Page>) : undefined,
  );
  pages.set(version, found);
  found.then(
    (page) => page || pages.delete(version),
    () => pages.delete(version),
  );
  return found.catch(() => undefined);
}

/** Fetches the page while the computer is still being looked for. */
async function ahead(version: string) {
  const page = await about(version);
  if (!page) return;
  const one = (rel: string, href: string) =>
    document.head.append(
      make("link", { rel, href: `./${version}/${href}`, ...(rel === "preload" ? { as: "style" } : {}) }),
    );
  one("modulepreload", page.script);
  for (const style of page.styles) one("preload", style);
}

const addStyle = (href: string) =>
  new Promise<void>((done, failed) => {
    document.head.append(
      make("link", { rel: "stylesheet", href, onload: () => done(), onerror: () => failed(new Error(href)) }),
    );
  });

function begin() {
  const kept = read<Kept>(PLACE);
  const text = location.hash.slice(1);
  const code = readCode(text);
  dontTry(kept?.code);
  if (code && !(kept && tried().includes(code.secret))) {
    if (/iPhone|iPad/.test(ofDevice()) && !onHomeScreen()) {
      void load().catch(() => {});
      return offerHomeScreen(text);
    }
    return void pair(text);
  }
  if (code) withoutCode();
  if (kept) return void open(kept);
  askForCode(text && !text.startsWith("/") ? words.not_a_code : undefined);
}

// A new code, opened where L-Ai is open already, only changes the end of the address. L-Ai's own places look different.
addEventListener("hashchange", () => {
  if (readCode(location.hash.slice(1))) location.reload();
});

// Nobody may show this inside of another page.
if (top !== self) main.replaceChildren();
else if (!("DecompressionStream" in window) || !("withResolvers" in Promise))
  show(make("h1", {}, words.old), make("p", {}, words.old_why));
else begin();
if (location.protocol === "https:") void navigator.serviceWorker?.register("./sw.js").catch(() => {});
