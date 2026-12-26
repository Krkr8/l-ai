import { describe, expect, it } from "vitest";
import type { Message } from "../state/types";
import { Pen } from "./arrival";

const message = (
  text: string,
  state: Message["state"] = "writing",
  more: Message["parts"] = [],
): Message => ({
  id: "m",
  chat: "c",
  parent: null,
  role: "assistant",
  state,
  problem: null,
  model: null,
  created: 0,
  usage: null,
  versions: ["m"],
  parts: [{ id: 1, kind: "text", text, data: null }, ...more],
});
const FRAME = 1 / 60;
const shown = (pen: Pen) =>
  pen
    .visible()
    .map((part) => part.text)
    .join("|").length;

describe("a reply that arrives", () => {
  it("is spread out evenly when it comes in bursts", () => {
    const pen = new Pen(message(""));
    let text = "";
    const seen: number[] = [];
    for (let frame = 0; frame < 600; frame++) {
      if (frame % 30 === 0) text += "words ".repeat(25); // 300 letters a second, twice a second
      pen.take(message(text));
      pen.move(FRAME);
      seen.push(shown(pen));
    }
    // Once it knows the pace, no tenth of a second is empty or more than three times the average.
    for (let frame = 300; frame < 594; frame += 6) {
      const step = (seen[frame + 6] ?? 0) - (seen[frame] ?? 0);
      expect(step).toBeGreaterThan(0);
      expect(step).toBeLessThanOrEqual(90);
    }
    expect(text.length - shown(pen)).toBeLessThan(250);
  });

  it("is never far behind a very fast model", () => {
    const pen = new Pen(message(""));
    let text = "";
    for (let frame = 0; frame < 180; frame++) {
      text += "word ".repeat(10); // 3000 letters a second
      pen.take(message(text));
      pen.move(FRAME);
    }
    expect((text.length - shown(pen)) / 3000).toBeLessThan(0.6);
  });

  it("ends soon after the model has finished", () => {
    const pen = new Pen(message(""));
    pen.take(message("word ".repeat(200), "done"));
    let frames = 0;
    while (!pen.finished && frames < 1000) {
      pen.move(FRAME);
      frames++;
    }
    expect(frames * FRAME).toBeLessThan(2);
    expect(shown(pen)).toBe(1000);
  });

  it("shows a step only when the text before it was shown", () => {
    const pen = new Pen(message(""));
    pen.take(message("one two three", "writing", [{ id: 2, kind: "step", text: "", data: { what: "x" } }]));
    pen.move(0.001);
    expect(pen.visible().length).toBe(1);
    for (let frame = 0; frame < 60; frame++) pen.move(FRAME);
    expect(pen.visible().map((part) => part.text)).toEqual(["one two three", ""]);
  });

  it("goes on until the last step can be seen", () => {
    const pen = new Pen(message(""));
    pen.take(message("one two", "done", [{ id: 2, kind: "note", text: "", data: { what: "x" } }]));
    for (let frame = 0; pen.behind && frame < 60; frame++) pen.move(FRAME);
    expect(pen.visible().length).toBe(2);
    expect(pen.finished).toBe(true);
  });

  it("goes on after something was taken back", () => {
    const pen = new Pen(message(""));
    pen.take(message("I've done it."));
    for (let frame = 0; frame < 60; frame++) pen.move(FRAME);
    expect(shown(pen)).toBeGreaterThan(0);
    const none = { ...message(""), parts: [] };
    pen.take(none);
    expect(pen.visible()).toEqual([]);
    pen.take({
      ...none,
      parts: [{ id: 7, kind: "text", text: "Not yet, sorry.", data: null }],
      state: "done",
    });
    for (let frame = 0; frame < 60; frame++) pen.move(FRAME);
    expect(pen.visible().map((part) => part.text)).toEqual(["Not yet, sorry."]);
    expect(pen.finished).toBe(true);
  });

  it("starts with what was there when the page was opened", () => {
    expect(shown(new Pen(message("already here and mor")))).toBe(20);
  });
});
