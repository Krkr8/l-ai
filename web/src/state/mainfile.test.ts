import { describe, expect, it } from "vitest";
import { headings, meet, type Work } from "./mainfile";
import type { MainFile } from "./types";

const file = (text: string): MainFile => ({
  text,
  base: `base of ${text}`,
  path: "",
  problem: null,
  tokens: 1,
});
const work = (text: string, saved = text): Work => ({ text, saved, base: `base of ${saved}`, trouble: null });

describe("the main file, changed somewhere else", () => {
  it("is taken over when nothing was written here", () => {
    expect(meet(work("old"), file("new"), null)).toEqual(work("new"));
  });
  it("never replaces what was written here", () => {
    const mine = work("mine", "old");
    expect(meet(mine, file("other"), null)).toBe(mine);
  });
  it("is nothing new when it is what this page just saved", () => {
    expect(meet(work("mine and more", "old"), file("mine"), "mine")).toEqual({
      ...work("mine and more", "mine"),
    });
  });
  it("settles a conflict when both are the same in the end", () => {
    expect(meet({ ...work("same", "old"), trouble: "conflict" }, file("same"), null)).toEqual(work("same"));
  });
  it("changes nothing when it didn't change", () => {
    const now = work("mine", "old");
    expect(meet(now, file("old"), null)).toBe(now);
  });
});

describe("headings", () => {
  it("are found in their order, and not inside code", () => {
    expect(headings("# About me\ntext\n```\n# not this\n```\n## What I like ##\n#nor this")).toEqual([
      "About me",
      "What I like",
    ]);
  });
});
