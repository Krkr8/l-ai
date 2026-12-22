/** Why nothing new has come for a while. */
import type { Message } from "../state/types";
import type { Word } from "../words";

const HERE = "here/"; // models that L-Ai runs itself, one answer after the other

type Around = {
  /** Whether it has been quiet for so long that it looks as if nobody answers. */
  long: boolean;
  /** The message that a model on this computer is writing right now. */
  answering: string | null;
  /** Whether the model on this computer is only starting. */
  starting: boolean;
  /** Whether what is said goes to another computer. */
  away: boolean;
  /** Whether a picture came along with the question, and the model can see it. */
  picture: boolean;
};

/** Nothing, when the last thing in the reply says itself what is going on. */
export function whyWaiting(
  message: Message,
  { long, answering, starting, away, picture }: Around,
): Word | null {
  if (message.state !== "writing") return null;
  const last = message.parts.at(-1);
  if (last?.kind === "thought") return null;
  if (last?.kind === "action" && last.data?.state === "running") return long ? "wait.no_answer" : null;
  // A message that comes by itself looks things up first. Only then a model has to do with it.
  if (message.parts[0]?.kind === "scheduled" && (last?.kind === "scheduled" || last?.kind === "action"))
    return "wait.looking";
  if (message.model?.startsWith(HERE) && answering && answering !== message.id) return "wait.other";
  if (last?.kind === "step" && last.data?.state === "busy") return null;
  if (message.model?.startsWith(HERE) && starting) return "step.starting_model"; // for another chat
  if (away) return "wait.away";
  if (picture && !message.parts.some((part) => part.kind === "action")) return "wait.picture";
  return last?.kind === "text" ? "step.thinking" : "wait.reading";
}
