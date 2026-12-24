import { afterEach, expect, it, vi } from "vitest";
import { listenTo } from "./way";

vi.stubGlobal("EventSource", { CONNECTING: 0, OPEN: 1, CLOSED: 2 }); // jsdom has none
afterEach(() => {
  delete window.farAway;
});

const parts = (...all: string[]) =>
  new Response(
    new ReadableStream({
      start(into) {
        for (const one of all) into.enqueue(new TextEncoder().encode(one));
        into.close();
      },
    }),
  );

it("hears events however they are cut, and goes on where it broke off", async () => {
  const asked: (string | null)[] = [];
  const answers = [
    parts("id: a-1\nda", 'ta: {"x":\ndata: "é"}\n', "\n: still here\n\nid: a-2\n"),
    parts("id: a-3\ndata: 3\n\n"),
  ];
  window.farAway = async (_, how) => {
    asked.push(new Headers(how?.headers).get("last-event-id"));
    return answers.shift() ?? new Promise(() => {});
  };
  const heard: string[] = [];
  const stream = listenTo("/api/events");
  let broke = 0;
  stream.onerror = () => broke++;
  stream.onmessage = (event) => heard.push(`${event.lastEventId} ${event.data}`);
  await vi.waitFor(() => expect(heard).toEqual(['a-1 {"x":\n"é"}', "a-3 3"]), 3000);
  expect(asked.slice(0, 2)).toEqual([null, "a-1"]);
  expect(broke).toBeGreaterThan(0);
  stream.close();
  expect(stream.readyState).toBe(2);
});

it("doesn't go on after a refusal", async () => {
  let asked = 0;
  window.farAway = async () => {
    asked++;
    return new Response("", { status: 403 });
  };
  const stream = listenTo("/api/events");
  const failed = new Promise((done) => {
    stream.onerror = done;
  });
  await failed;
  expect(stream.readyState).toBe(2);
  expect(asked).toBe(1);
});
