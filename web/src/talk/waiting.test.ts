import { expect, it } from "vitest";
import type { Chat, Message, Part } from "../state/types";
import { whyWaiting } from "./waiting";

const chat = (id: string, updated: number, more: Partial<Chat> = {}): Chat => ({
  id,
  title: id,
  project: null,
  model: "here/small",
  think: null,
  pinned: false,
  updated,
  writing: true,
  waiting: false,
  today: false,
  ...more,
});
const reply = (parts: Partial<Part>[] = [], more: Partial<Message> = {}) =>
  ({
    id: "m",
    chat: "b",
    parent: "q",
    role: "assistant",
    state: "writing",
    model: "here/small",
    parts,
    ...more,
  }) as Message;
const around = { chats: [chat("b", 2)], standard: null, away: false, picture: false };

it("says what a reply waits for", () => {
  expect(whyWaiting(reply(), around)).toBe("wait.reading");
  expect(whyWaiting(reply(), { ...around, picture: true })).toBe("wait.picture");
  expect(whyWaiting(reply([], { model: "cloud/big" }), { ...around, away: true })).toBe("wait.away");
  expect(whyWaiting(reply([{ kind: "text", text: "So" }]), around)).toBe("step.thinking");
});

it("names the other chat only to the one that came later, and only for models that answer one at a time", () => {
  const both = [chat("a", 1), chat("b", 2)];
  expect(whyWaiting(reply(), { ...around, chats: both })).toBe("wait.other");
  expect(whyWaiting(reply([], { chat: "a" }), { ...around, chats: both })).toBe("wait.reading");
  expect(whyWaiting(reply(), { ...around, chats: [chat("a", 1, { model: "ollama/x" }), chat("b", 2)] })).toBe(
    "wait.reading",
  );
  const usual = [chat("a", 1, { model: null, today: true }), chat("b", 2)];
  expect(whyWaiting(reply(), { ...around, chats: usual, standard: "here/small" })).toBe("wait.other");
  expect(whyWaiting(reply([], { model: "ollama/x" }), { ...around, chats: both })).toBe("wait.reading");
});

it("is quiet when something says so itself, or nothing is being written", () => {
  expect(
    whyWaiting(reply([{ kind: "step", data: { what: "starting_model", state: "busy" } }]), around),
  ).toBeNull();
  expect(whyWaiting(reply([{ kind: "thought", text: "Hm" }]), around)).toBeNull();
  expect(whyWaiting(reply([{ kind: "action", data: { state: "running" } }]), around)).toBeNull();
  expect(whyWaiting(reply([], { state: "waiting" }), around)).toBeNull();
});
