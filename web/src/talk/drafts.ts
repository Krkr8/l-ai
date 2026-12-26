/** What was typed but not sent, for each chat. It is still there after a restart, and stays on this device. */
import type { Quote } from "../state/actions";
import { at, MOST, put } from "../state/attached";
import { shared } from "../state/little";
import { get, subscribe } from "../state/store";

const OURS = "l-ai draft ";
const QUOTES = "l-ai quote ";
const LONGEST = 100_000; // letters. More than that is remembered only as long as the window is open
const now = new Map<string, string>();

/** The place of a temporary chat that has no message yet. */
export const TEMPORARY = "temporary";
/** What belongs to a temporary chat is only remembered as long as the window is open. */
const passing = (place: string) =>
  place === TEMPORARY || Boolean(get().chats.find((one) => one.id === place)?.temporary);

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
    if (text && text.length <= LONGEST && !passing(place)) localStorage.setItem(OURS + place, text);
    else localStorage.removeItem(OURS + place);
  } catch {
    // The browser has no room for it. It is still known here.
  }
}

/** What is written and attached goes along when somebody decides otherwise about the chat it is for. */
export function moveDraft(from: string, to: string) {
  const text = [draftOf(to), draftOf(from)].filter(Boolean).join("\n\n");
  keepDraft(from, "");
  keepDraft(to, text);
  put(to, [...at(to), ...at(from)].slice(0, MOST));
  put(from, []);
}

/** The place whose draft was changed by something else than its message box, and how many times that happened. */
export const added = shared({ place: "", times: 0 });

/** Words that arrive late. The box they were meant for may be gone, and a new one may be there. */
export function addToDraft(place: string, text: string) {
  keepDraft(place, text);
  added.set({ place, times: added.get().times + 1 });
}

/** [key] tells apart what was marked twice. */
export type Marked = Quote & { key: string };
const NONE: Marked[] = [];
const quotes = new Map<string, Marked[]>();
const changes = shared(0);

/** The passages that the next message in this chat answers to. */
export function quotesOf(place: string): Marked[] {
  const known = quotes.get(place);
  if (known) return known;
  let kept: Marked[] = NONE;
  try {
    const found = JSON.parse(localStorage.getItem(QUOTES + place) ?? "null");
    if (Array.isArray(found)) kept = found;
  } catch {
    // Not something of ours.
  }
  quotes.set(place, kept);
  return kept;
}

export function useQuotes(place: string): Marked[] {
  changes.use();
  return quotesOf(place);
}

export function keepQuotes(place: string, found: Marked[]) {
  quotes.set(place, found);
  changes.set(changes.get() + 1);
  try {
    if (found.length && !passing(place)) localStorage.setItem(QUOTES + place, JSON.stringify(found));
    else localStorage.removeItem(QUOTES + place);
  } catch {
    // The browser has no room for it. It is still known here.
  }
}

export const sayAbout = (place: string, key: string, about: string) =>
  keepQuotes(
    place,
    quotesOf(place).map((one) => (one.key === key ? { ...one, about } : one)),
  );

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
