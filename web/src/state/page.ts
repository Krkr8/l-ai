/** What is open on this page, as opposed to what the engine knows. */
import { problem } from "../words";
import { Problem } from "./api";
import { shared } from "./little";

/** [undo] is offered with the words [label], "Undo" when there are none. */
export type Notice = { text: string; undo?: () => void; label?: string };

export const drawer = shared(false);
export const finding = shared(false);
/** The chat or project that is getting another name, and where: in the list or above the page. */
export const renaming = shared<`${"side" | "top"} ${string}` | null>(null);
/** Whether a chat that hasn't begun yet should think first. */
export const freshThink = shared<boolean | null>(null);
/** The model for the next new chat, when it is another one than usual. */
export const freshModel = shared<string | null>(null);
/** The way in which a model is being added, while that window is open. */
export const adding = shared<string | null>(null);
/** A connector that is being added or signed in to, while that window is open. Without an id it isn't known yet. */
export const connecting = shared<{
  id: string | null;
  address?: string;
  name?: string;
  at_once?: boolean; // the person clicked on "Sign in" already
} | null>(null);
/** A scheduled message that is being made or changed, while that window is open. */
export const scheduling = shared<{ id?: string; example?: string; kept?: unknown } | null>(null);
/** What is about to be put into the main file. */
export const noting = shared<string | null>(null);
/** Whether a project is being made, and the chat that should go into it. */
/** The window for a saved prompt: one that is there, or a new one. */
export const prompting = shared<{ id: string | null } | null>(null);
export const founding = shared<{ chat: string | null } | null>(null);
/** The message to go to, and the words in it to mark. */
export const seeking = shared<{ chat: string; message: string; marks: string[] } | null>(null);
/** The words to go to in the main file. */
export const seekingLine = shared<string | null>(null);
export const notice = shared<Notice | null>(null);

let timer: ReturnType<typeof setTimeout> | undefined;

export function say(text: string, undo?: () => void, label?: string) {
  clearTimeout(timer);
  notice.set(undo ? { text, undo, ...(label ? { label } : {}) } : { text });
  timer = setTimeout(() => notice.set(null), undo ? 8000 : 3000);
}

/** Carries something out and says so when it fails. */
export async function attempt<T>(what: Promise<T>): Promise<T | undefined> {
  try {
    return await what;
  } catch (error) {
    say(problem(error instanceof Problem ? error.code : "unknown"));
    return undefined;
  }
}
