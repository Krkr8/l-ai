/** Why nothing new has come for a while. */
import type { Chat, Message } from "../state/types";
import type { Word } from "../words";

const HERE = "here/"; // models that L-Ai runs itself, one answer after the other

type Around = {
  chats: Chat[];
  /** The model for chats that have none of their own. */
  standard: string | null;
  /** Whether what is said goes to another computer. */
  away: boolean;
  /** Whether a picture came along with the question. */
  picture: boolean;
};

/** Nothing, when the last thing in the reply says itself what is going on. */
export function whyWaiting(message: Message, { chats, standard, away, picture }: Around): Word | null {
  if (message.state !== "writing") return null;
  const last = message.parts.at(-1);
  if (last?.kind === "thought") return null;
  if (last?.kind === "step" && last.data?.state === "busy") return null;
  if (last?.kind === "action" && last.data?.state === "running") return null;
  const mine = chats.find((one) => one.id === message.chat);
  const before = (one: Chat) =>
    one !== mine &&
    one.writing &&
    (one.model ?? standard)?.startsWith(HERE) &&
    one.updated < (mine?.updated ?? 0);
  if (message.model?.startsWith(HERE) && chats.some(before)) return "wait.other";
  if (away) return "wait.away";
  if (picture && !message.parts.some((part) => part.kind === "action")) return "wait.picture";
  return last?.kind === "text" ? "step.thinking" : "wait.reading";
}
