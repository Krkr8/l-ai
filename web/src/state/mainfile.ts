/**
 * The main file while somebody writes in it here.
 *
 * It may be changed somewhere else at any time: in another program, on the phone, by a card in a chat. What is
 * written here and not saved yet is never replaced by that. It lives outside of the page that shows it, so that
 * leaving that page loses nothing.
 */
import * as actions from "./actions";
import { Problem } from "./api";
import { shared } from "./little";
import { get, subscribe } from "./store";
import type { MainFile } from "./types";

export type Work = {
  text: string;
  /** What the file had in it, as far as this page knows. */
  saved: string;
  base: string;
  trouble: null | "conflict" | "failed";
};

export const work = shared<Work>({ text: "", saved: "", base: "", trouble: null });

const PAUSE = 500; // milliseconds without typing before it is saved
const AGAIN = 2500;
let timer: ReturnType<typeof setTimeout> | undefined;
let sending: string | null = null;
/** What was written here when both had changed. The engine keeps it under the earlier versions. */
let kept: string | null = null;

/** What becomes of the text here when the file is found in another state. */
export function meet(work: Work, main: MainFile, sending: string | null): Work {
  if (main.base === work.base && main.text === work.saved) return work;
  if (main.text === work.text) return { text: main.text, saved: main.text, base: main.base, trouble: null };
  if (work.text === work.saved) return { text: main.text, saved: main.text, base: main.base, trouble: null };
  if (main.text === sending) return { ...work, saved: main.text, base: main.base };
  return work; // saving will find out that both have changed
}

function follow() {
  const known = get();
  if (!known.loaded) return;
  const before = work.get();
  const next = meet(before, known.main, sending);
  work.set(next);
  if (next === before && next.base !== known.main.base && next.text !== next.saved) later(0);
}
subscribe(follow);

function later(pause: number) {
  clearTimeout(timer);
  timer = setTimeout(save, pause);
}

export function write(text: string) {
  work.set({ ...work.get(), text });
  if (work.get().trouble !== "conflict") later(PAUSE);
}

/** [last] when the page is about to close. Then what was written since a conflict has to be kept as well. */
export async function save(last = false): Promise<void> {
  clearTimeout(timer);
  const { text, saved, base, trouble } = work.get();
  if (text === saved || (trouble === "conflict" && (!last || text === kept))) return;
  if (sending !== null) return later(50);
  sending = text;
  try {
    const { base: now } = await actions.saveMain(text, base, last);
    work.set({ ...work.get(), saved: text, base: now, trouble: null });
  } catch (error) {
    const conflict = error instanceof Problem && error.code === "main_changed";
    if (conflict) kept = text;
    work.set({ ...work.get(), trouble: conflict ? "conflict" : "failed" });
    if (!conflict) later(AGAIN);
  }
  sending = null;
  follow();
  if (work.get().text !== work.get().saved && !work.get().trouble) later(PAUSE);
}

/** The text that isn't chosen can be found under the earlier versions. */
export async function choose(which: "mine" | "other"): Promise<void> {
  if (which === "other") await save(true);
  const main = await actions.readMain();
  const { text } = work.get();
  if (which === "other")
    return work.set({ text: main.text, saved: main.text, base: main.base, trouble: null });
  work.set({ text, saved: main.text, base: main.base, trouble: null });
  await save();
}

/** The names of the parts of the file, in their order. What looks like a heading inside code isn't one. */
export function headings(text: string): string[] {
  const found: string[] = [];
  let fence = "";
  for (const line of text.split("\n")) {
    const start = line.trim();
    if (fence) {
      if (start.startsWith(fence) && !start.replace(/[`~]/g, "")) fence = "";
      continue;
    }
    const opens = /^(`{3,}|~{3,})/.exec(start);
    if (opens) fence = opens[0];
    const name = /^ {0,3}#{1,6}\s+(.*?)\s*#*\s*$/.exec(line)?.[1];
    if (!opens && name && !found.includes(name)) found.push(name);
  }
  return found;
}
