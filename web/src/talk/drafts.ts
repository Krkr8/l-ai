/** What was typed but not sent, for each chat. It is still there after a restart, and stays on this device. */
import { get, subscribe } from "../state/store";

const OURS = "l-ai draft ";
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
    if (name.startsWith(OURS) && !there.has(name.slice(OURS.length))) localStorage.removeItem(name);
});
