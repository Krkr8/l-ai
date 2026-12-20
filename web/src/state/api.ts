import type { ReplyProblem } from "./types";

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

/** A file goes as it is, everything else as JSON. [last] is for what is sent while the page is closing. */
export async function ask<T>(method: string, path: string, body?: unknown, last = false): Promise<T> {
  const content =
    body === undefined
      ? {}
      : body instanceof Blob
        ? { body, headers: { "Content-Type": "application/octet-stream" } }
        : { body: JSON.stringify(body), headers: { "Content-Type": "application/json" } };
  let answer: Response;
  try {
    answer = await fetch(`/api${path}`, {
      method,
      keepalive: last,
      ...content,
    });
  } catch {
    throw new Problem("engine_away");
  }
  if (answer.ok) return (await answer.json()) as T;
  const told = await answer.json().catch(() => ({}));
  throw new Problem(typeof told.problem === "string" ? told.problem : "unknown", told.facts);
}

/** `crypto.randomUUID` is missing on the phone, where the page isn't on localhost. */
export function randomKey(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}
