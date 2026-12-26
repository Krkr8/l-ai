import { describe, expect, it } from "vitest";
import { inPieces, toSay } from "./spoken";

describe("what is read aloud", () => {
  it("leaves out what nobody can listen to", () => {
    const text = [
      "## Baking bread",
      "",
      "Mix **500 g** of flour with `yeast`, then *wait*.",
      "",
      "```python",
      "print('not this')",
      "```",
      "",
      "| Step | Time |",
      "| --- | --- |",
      "| Rising | 2 hours |",
      "",
      "It's done ([example.org](https://example.org/bread), [2](https://example.org)). More [about yeast](https://example.org/yeast).",
      "",
      "![a loaf](https://example.org/loaf.png)",
      "",
      "$$\\int_0^1 x\\,dx$$",
    ].join("\n");
    expect(toSay(text)).toEqual([
      "Baking bread.",
      "Mix 500 g of flour with yeast, then wait.",
      "Step, Time.",
      "Rising, 2 hours.",
      "It's done. More about yeast.",
    ]);
  });

  it("reads lists line by line, with their numbers", () => {
    expect(toSay("1. Knead\n2. Rest:\n   - warm\n   - dark\n\n> Never hurry!\n\n- [x] Buy flour")).toEqual([
      "1. Knead.",
      "2. Rest:",
      "warm.",
      "dark.",
      "Never hurry!",
      "Buy flour.",
    ]);
  });

  it("reads a formula only when it is plain", () => {
    expect(toSay("The price is $5 \\times 3 = 15$.")).toEqual(["The price is 5 × 3 = 15."]);
    expect(toSay("Water $\\rightarrow$ steam, and $\\frac{a}{b}$ stays.")).toEqual([
      "Water → steam, and stays.",
    ]);
    expect(toSay("It costs \\$30 &amp; more")).toEqual(["It costs $30 & more."]);
  });

  it("reads Arabic as it is", () => {
    expect(toSay("**الخبز** جاهز؟\n\nنعم")).toEqual(["الخبز جاهز؟", "نعم."]);
  });
});

describe("the pieces", () => {
  it("begin with one sentence, so that it starts soon", () => {
    const [first, second, ...rest] = inPieces(["One is short. Two is short too. Three as well.", "Four."]);
    expect(first).toBe("One is short.");
    expect(second).toBe("Two is short too. Three as well.\nFour.");
    expect(rest).toEqual([]);
  });

  it("are never too long, also without a full stop", () => {
    const long = Array.from({ length: 200 }, (_, at) => `word${at}`).join(" ");
    const pieces = inPieces([`${long}.`, "x".repeat(900)]);
    for (const one of pieces) expect(one.length).toBeLessThanOrEqual(300);
    expect(pieces.join(" ").replace(/\s+/g, "")).toBe(`${long}.${"x".repeat(900)}`.replace(/\s+/g, ""));
  });

  it("are none for nothing", () => {
    expect(inPieces(toSay("```\ncode\n```"))).toEqual([]);
  });
});
