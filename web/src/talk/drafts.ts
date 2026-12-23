/** What was typed but not sent, for each chat. It is still there after a restart, and stays on this device. */
import type { Quote } from "../state/actions";
import { shared } from "../state/little";
import { get, subscribe } from "../state/store";

const OURS = "l-ai draft ";
const QUOTES = "l-ai quote ";
const LONGEST = 100_000; // letters. More than that is remembered only as long as the window is open
const now = new Map<string, string>();

export function draftOf(place: string): string {
  const known = now.get(place);
  if (known !== undefined) return known;
  const kept = localStorage.getItem(OURS + place) ?? "";
  now.set(place, kept);
  return kept;
}

export function keepDraft(place: string, text: string) {
  now.set(place, text);
  try {
    if (text && text.length <= LONGEST) localStorage.setItem(OURS + place, text);
    else localStorage.removeItem(OURS + place);
  } catch {
    // The browser has no room for it. It is still known here.
  }
}

const quotes = new Map<string, Quote | null>();
const changes = shared(0);

/** The passage that the next message in this chat answers to. */
export function quoteOf(place: string): Quote | null {
  const known = quotes.get(place);
  if (known !== undefined) return known;
  let kept: Quote | null = null;
  try {
    kept = JSON.parse(localStorage.getItem(QUOTES + place) ?? "null");
  } catch {
    // Not something of ours.
  }
  quotes.set(place, kept);
  return kept;
}

export function useQuote(place: string): Quote | null {
  changes.use();
  return quoteOf(place);
}

export function keepQuote(place: string, quote: Quote | null) {
  quotes.set(place, quote);
  changes.set(changes.get() + 1);
  try {
    if (quote) localStorage.setItem(QUOTES + place, JSON.stringify(quote));
    else localStorage.removeItem(QUOTES + place);
  } catch {
    // The browser has no room for it. It is still known here.
  }
}

/** Once after the start: forgets what was typed in chats and projects that are gone. */
const stop = subscribe(() => {
  const { loaded, chats, projects } = get();
  if (!loaded) return;
  stop();
  const there = new Set([
    "",
    "quick",
    ...chats.map((one) => one.id),
    ...projects.map((one) => `project ${one.id}`),
  ]);
  for (const name of Object.keys(localStorage))
    for (const kind of [OURS, QUOTES])
      if (name.startsWith(kind) && !there.has(name.slice(kind.length))) localStorage.removeItem(name);
});
