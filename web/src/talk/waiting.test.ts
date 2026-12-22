import { expect, it } from "vitest";
import type { Message, Part } from "../state/types";
import { whyWaiting } from "./waiting";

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
const around = { long: false, answering: null, starting: false, away: false, picture: false };

it("says what a reply waits for", () => {
  expect(whyWaiting(reply(), around)).toBe("wait.reading");
  expect(whyWaiting(reply(), { ...around, picture: true })).toBe("wait.picture");
  expect(whyWaiting(reply([], { model: "cloud/big" }), { ...around, away: true })).toBe("wait.away");
  expect(whyWaiting(reply([{ kind: "text", text: "So" }]), around)).toBe("step.thinking");
});

it("names another answer only while one is written, and only for models that answer one at a time", () => {
  expect(whyWaiting(reply(), { ...around, answering: "other" })).toBe("wait.other");
  expect(whyWaiting(reply(), { ...around, starting: true })).toBe("step.starting_model");
  expect(whyWaiting(reply([], { model: "ollama/x" }), { ...around, starting: true })).toBe("wait.reading");
  expect(whyWaiting(reply(), { ...around, answering: "m" })).toBe("wait.reading");
  expect(whyWaiting(reply([], { model: "ollama/x" }), { ...around, answering: "other" })).toBe(
    "wait.reading",
  );
});

it("knows that a message that comes by itself looks things up before any model has to do with it", () => {
  const own: Partial<Part> = { kind: "scheduled" };
  const looked: Partial<Part> = { kind: "action", data: { state: "done" } };
  const wording: Partial<Part> = { kind: "step", data: { what: "wording", state: "busy" } };
  const later = { ...around, answering: "other" };
  expect(whyWaiting(reply([own]), later)).toBe("wait.looking");
  expect(whyWaiting(reply([own, looked]), later)).toBe("wait.looking");
  expect(whyWaiting(reply([own, looked, wording]), later)).toBe("wait.other");
  expect(whyWaiting(reply([own, looked, wording]), around)).toBeNull();
});

it("is quiet when something says so itself, or nothing is being written", () => {
  expect(
    whyWaiting(reply([{ kind: "step", data: { what: "starting_model", state: "busy" } }]), around),
  ).toBeNull();
  expect(whyWaiting(reply([{ kind: "thought", text: "Hm" }]), around)).toBeNull();
  expect(whyWaiting(reply([{ kind: "action", data: { state: "running" } }]), around)).toBeNull();
  expect(whyWaiting(reply([{ kind: "action", data: { state: "running" } }]), { ...around, long: true })).toBe(
    "wait.no_answer",
  );
  expect(whyWaiting(reply([], { state: "waiting" }), around)).toBeNull();
});
