import type { ReplyProblem } from "./types";
import { go } from "./way";

/** Talks to the engine. Every request that fails becomes a [Problem] with a code the page has words for. */
export class Problem extends Error {
  constructor(
    readonly code: string,
    /** What a model's provider said. */
    readonly facts: ReplyProblem | null = null,
  ) {
    super(code);
  }
}

type How = {
  /** It is sent while the page is closing. */
  last?: boolean;
  /** How many milliseconds it may take. */
  patience?: number;
  /** Ends it when nobody wants the answer any more. */
  signal?: AbortSignal;
};

/** A file goes as it is, everything else as JSON. */
export const ask = async <T>(method: string, path: string, body?: unknown, how: How = {}): Promise<T> =>
  (await answerTo(method, path, body, how)).json();

/** For an answer that is a file itself. */
export const askForFile = async (
  method: string,
  path: string,
  body?: unknown,
  how: How = {},
): Promise<Blob> => (await answerTo(method, path, body, how)).blob();

async function answerTo(method: string, path: string, body: unknown, how: How = {}): Promise<Response> {
  const content =
    body === undefined
      ? {}
      : body instanceof Blob
        ? { body, headers: { "Content-Type": "application/octet-stream" } }
        : { body: JSON.stringify(body), headers: { "Content-Type": "application/json" } };
  let answer: Response;
  try {
    answer = await go(`/api${path}`, {
      method,
      keepalive: how.last ?? false,
      ...(how.patience ? { signal: AbortSignal.timeout(how.patience) } : {}),
      ...(how.signal ? { signal: how.signal } : {}),
      ...content,
    });
  } catch {
    throw new Problem("engine_away");
  }
  if (answer.ok) return answer;
  const told = await answer.json().catch(() => ({}));
  // Tailscale answers by itself when L-Ai isn't running on the other computer.
  if (!told.problem && answer.status >= 502) throw new Problem("engine_away");
  throw new Problem(typeof told.problem === "string" ? told.problem : "unknown", told.facts);
}

/** `crypto.randomUUID` is missing on the phone, where the page isn't on localhost. */
export function randomKey(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}
