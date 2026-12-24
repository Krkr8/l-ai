import { useEffect, useState } from "react";

/**
 * How this page reaches the engine. At the computer and through Tailscale that is the address it came from. On a phone
 * with L-Ai's own way the page comes from the web, and what loaded it has left a way to the computer: see `web/phone`.
 */
type Ask = (path: string, how?: RequestInit) => Promise<Response>;

declare global {
  interface Window {
    farAway?: Ask;
  }
}

export const go: Ask = (path, how) => (window.farAway ?? fetch)(path, how);

/** What an `EventSource` has, as far as this page needs it. */
export type Listening = Pick<EventSource, "readyState" | "close"> & {
  onopen: ((event: Event) => void) | null;
  onmessage: ((event: MessageEvent) => void) | null;
  onerror: ((event: Event) => void) | null;
};

export const listenTo = (path: string): Listening =>
  window.farAway ? new FarEvents(path) : new EventSource(path);

const PAUSE = 1000;

/** The same over the other way, where a browser has nothing for it. It tries again by itself too. */
class FarEvents implements Listening {
  readyState: number = EventSource.CONNECTING;
  onopen: Listening["onopen"] = null;
  onmessage: Listening["onmessage"] = null;
  onerror: Listening["onerror"] = null;
  private readonly ending = new AbortController();
  private last = "";

  constructor(private readonly path: string) {
    void this.follow();
  }

  close() {
    this.readyState = EventSource.CLOSED;
    this.ending.abort();
  }

  private async follow() {
    while (this.readyState !== EventSource.CLOSED) {
      try {
        const answer = await go(this.path, {
          headers: { Accept: "text/event-stream", ...(this.last ? { "Last-Event-ID": this.last } : {}) },
          signal: this.ending.signal,
        });
        if (!answer.ok || !answer.body) {
          this.readyState = EventSource.CLOSED;
          this.onerror?.(new Event("error"));
          return;
        }
        if (this.ending.signal.aborted) return;
        this.readyState = EventSource.OPEN;
        this.onopen?.(new Event("open"));
        await this.read(answer.body);
      } catch {
        // It broke off. What was missed comes with the next one.
      }
      if (this.ending.signal.aborted) return;
      this.readyState = EventSource.CONNECTING;
      this.onerror?.(new Event("error"));
      await new Promise((done) => setTimeout(done, PAUSE));
    }
  }

  private async read(body: ReadableStream<Uint8Array>) {
    const parts = body.getReader();
    const text = new TextDecoder();
    let rest = "";
    for (;;) {
      const { done, value } = await parts.read();
      if (done || this.ending.signal.aborted) return;
      const blocks = (rest + text.decode(value, { stream: true })).replaceAll("\r\n", "\n").split("\n\n");
      rest = blocks.pop() ?? "";
      for (const block of blocks) this.take(block);
    }
  }

  private take(block: string) {
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("id:")) this.last = line.slice(3).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
    }
    if (data.length && !this.ending.signal.aborted)
      this.onmessage?.(new MessageEvent("message", { data: data.join("\n"), lastEventId: this.last }));
  }
}

/** Where something of the engine can be opened or saved from. */
export async function addressOf(path: string): Promise<string> {
  if (!window.farAway) return path;
  const answer = await go(path);
  if (!answer.ok) throw new Error(String(answer.status));
  return URL.createObjectURL(await answer.blob());
}

const pictures = new Map<string, Promise<string>>();

/** What was just sent there needn't be fetched back over a slow way. */
export function known(path: string, content: Blob) {
  if (window.farAway) pictures.set(path, Promise.resolve(URL.createObjectURL(content)));
}

/** For a picture. What its address shows never changes, so it is fetched once. */
export function useAddress(path: string): string | undefined {
  const [found, setFound] = useState(() => (window.farAway ? undefined : path));
  useEffect(() => {
    let wanted = true;
    const coming = pictures.get(path) ?? addressOf(path);
    pictures.set(path, coming);
    coming.then(
      (address) => wanted && setFound(address),
      () => pictures.delete(path), // the next one tries again
    );
    return () => {
      wanted = false;
    };
  }, [path]);
  return found;
}
