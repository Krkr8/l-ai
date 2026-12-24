import type { Far } from "./code";

/** What `link/src/phone.rs` gives. It is put beside this page by `scripts/build-phone.mjs`. */
type Heard = {
  line: string;
  next: () => Promise<Uint8Array | undefined>;
  stop: () => void;
  free: () => void;
};
type Link = { ask: (question: string, content?: Uint8Array) => Promise<Heard> };
type Program = {
  default: () => Promise<unknown>;
  new_key: () => string;
  Link: { open: (key: string, to: string, relay: string | undefined, own: boolean) => Promise<Link> };
};
export type Ask = (path: string, how?: RequestInit) => Promise<Response>;

let program: Promise<Program> | undefined;

export function load(): Promise<Program> {
  program ??= (async () => {
    const found = (await import(
      /* @vite-ignore */ new URL(import.meta.env.VITE_LINK, document.baseURI).href
    )) as Program;
    await found.default();
    return found;
  })();
  program.catch(() => {
    program = undefined;
  });
  return program;
}

export const newKey = async () => (await load()).new_key();

let open: { key: string; to: string; ask: Promise<Ask> } | undefined;

/** Gives something that works like `fetch`, and asks the computer over the relay. */
export function reach(key: string, far: Far): Promise<Ask> {
  if (open?.key === key && open.to === far.to) return open.ask;
  const ask = begin(key, far);
  open = { key, to: far.to, ask };
  ask.catch(() => {
    open = undefined;
  });
  return ask;
}

async function begin(key: string, far: Far): Promise<Ask> {
  const { Link } = await load();
  const link = await Link.open(key, far.to, far.relay || undefined, far.own);
  return async (path, how = {}) => {
    const { signal } = how;
    signal?.throwIfAborted();
    const content = how.body == null ? undefined : new Uint8Array(await new Response(how.body).arrayBuffer());
    const headers = new Headers(how.headers);
    if (!headers.get("accept")?.includes("event-stream")) headers.set("accept-encoding", "gzip");
    if (content) headers.set("content-length", String(content.length));
    const question = JSON.stringify({ method: how.method ?? "GET", path, headers: [...headers] });
    const asking = link.ask(question, content);
    const heard = await orAborted(
      asking,
      signal,
      () => void asking.then((late) => late.stop()).catch(() => {}),
    );
    const said = JSON.parse(heard.line) as { status: number; headers: [string, string][] };
    const back = new Headers(said.headers);
    signal?.addEventListener("abort", () => heard.stop(), { once: true });
    let body: ReadableStream<BufferSource> = new ReadableStream<Uint8Array<ArrayBuffer>>({
      async pull(into) {
        const part = await heard.next();
        if (signal?.aborted) return into.error(signal.reason);
        if (part) into.enqueue(part as Uint8Array<ArrayBuffer>);
        else into.close();
      },
      cancel: () => heard.stop(),
    });
    if (back.get("content-encoding") === "gzip") {
      body = body.pipeThrough(new DecompressionStream("gzip"));
      back.delete("content-encoding");
      back.delete("content-length");
    }
    const empty = [204, 205, 304].includes(said.status);
    return new Response(empty ? null : body, { status: said.status, headers: back });
  };
}

function orAborted<T>(
  what: Promise<T>,
  signal: AbortSignal | null | undefined,
  after: () => void,
): Promise<T> {
  if (!signal) return what;
  return new Promise((done, failed) => {
    const abort = () => {
      after();
      failed(signal.reason);
    };
    signal.addEventListener("abort", abort, { once: true });
    what.then(done, failed).finally(() => signal.removeEventListener("abort", abort));
  });
}
