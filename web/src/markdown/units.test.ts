import { describe, expect, it } from "vitest";
import { Units } from "./units";

/** Lets [text] arrive in pieces of [size] letters and returns what was shown after each step. */
function arrive(text: string, size: number): string[] {
  const units = new Units();
  const seen: string[] = [];
  for (let end = size; end < text.length + size; end += size) {
    const so_far = text.slice(0, end);
    while (units.next(so_far, end >= text.length)) seen.push(text.slice(0, units.at));
  }
  return seen;
}

const pieces = (text: string) => {
  const ends = arrive(text, 1).map((shown) => shown.length);
  return ends.map((end, index) => text.slice(ends[index - 1] ?? 0, end));
};

describe("pieces of arriving Markdown", () => {
  it("are words", () => {
    expect(pieces("One two  three.\n\nFour")).toEqual(["One", " two", "  three.", "\n\nFour"]);
  });

  it("keep signs at the start of a line with the first word", () => {
    expect(pieces("- one two\n- [x] done\n## Head line\n12. twelve")).toEqual([
      "- one",
      " two",
      "\n- [x] done",
      "\n## Head",
      " line",
      "\n12. twelve",
    ]);
  });

  it("keep formulas, links and code whole", () => {
    expect(pieces("so $x + 1$ and [a b](https://x.y/z) or `a b` is")).toEqual([
      "so",
      " $x + 1$",
      " and",
      " [a b](https://x.y/z)",
      " or",
      " `a b`",
      " is",
    ]);
    expect(pieces("is \\(a + b\\).\n\n$$\na = b\n$$\n\nend")).toEqual([
      "is",
      " \\(a + b\\).",
      "\n\n$$\na = b\n$$",
      "\n\nend",
    ]);
  });

  it("don't hold money back", () => {
    expect(arrive("It costs $5 or so", 100)).toContain("It costs $5");
    const units = new Units();
    const seen: number[] = [];
    while (units.next("It costs $5 or mo", false)) seen.push(units.at);
    expect(seen.at(-1)).toBe("It costs $5 or".length);
  });

  it("start a table with its first full row and go on row by row", () => {
    const table = "| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |\n\nend";
    expect(pieces(table)).toEqual(["| a | b |\n|---|---|\n| 1 | 2 |", "\n| 3 | 4 |", "\n\nend"]);
  });

  it("show fences at once and code by words", () => {
    expect(pieces("```js\nlet a = 1;\n  b $x\n```\nend")).toEqual([
      "```js",
      "\nlet",
      " a",
      " =",
      " 1;",
      "\n  b",
      " $x",
      "\n```",
      "\nend",
    ]);
  });

  it("show every letter in the end, however it arrives", () => {
    const hard = "A [b](c\n| x\n|-\n```\n$$ `a <b [x] \\( **c\n- \n1.\n中文字 \\";
    for (const size of [1, 2, 3, 7, 100]) expect(arrive(hard, size).at(-1)).toBe(hard);
  });

  it("go on in the middle of code", () => {
    const text = "```\na b\nc [d e\n";
    const units = new Units(text, 8);
    units.next(text, false);
    expect(text.slice(0, units.at)).toBe("```\na b\nc");
  });
});
