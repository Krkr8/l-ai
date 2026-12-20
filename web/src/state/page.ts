/** What is open on this page, as opposed to what the engine knows. */
import { problem } from "../words";
import { Problem } from "./api";
import { shared } from "./little";

export type Notice = { text: string; undo?: () => void };

export const drawer = shared(false);
export const finding = shared(false);
/** The chat that is getting another name, and where: in the list or above the conversation. */
export const renaming = shared<`${"side" | "top"} ${string}` | null>(null);
/** Whether a chat that hasn't begun yet should think first. */
export const freshThink = shared<boolean | null>(null);
/** The way in which a model is being added, while that window is open. */
export const adding = shared<string | null>(null);
export const notice = shared<Notice | null>(null);

let timer: ReturnType<typeof setTimeout> | undefined;

export function say(text: string, undo?: () => void) {
  clearTimeout(timer);
  notice.set(undo ? { text, undo } : { text });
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
