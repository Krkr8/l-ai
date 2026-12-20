import { describe, expect, it } from "vitest";
import { day, inOneLine, labels, pieces, plain, pretty, seen } from "./values";

describe("values that are sent to a connector", () => {
  it("names them like a person would", () => {
    expect(pretty("due_date")).toBe("Due date");
    expect(pretty("dueDate")).toBe("Due date");
    expect(pretty("get-open-tasks")).toBe("Get open tasks");
    expect(pretty("page_URL")).toBe("Page URL");
  });
  it("shows days with their weekday", () => {
    expect(day("2026-03-19")).toBe("Thursday, March 19, 2026");
    expect(day("2026-03-19T14:30:00Z")).toBe("Thursday, March 19, 2026, 14:30 UTC");
    expect(day("2026-03-19T14:30")).toBe("Thursday, March 19, 2026, 14:30");
    expect(day("2026-02-30")).toBeUndefined();
    expect(day("version 2026-03-19")).toBeUndefined();
  });
  it("hides nothing", () => {
    expect(seen("a\u200bb\u202ec\u{e0041}\u0000")).toBe("a⟨U+200B⟩b⟨U+202E⟩c⟨U+E0041⟩⟨U+0000⟩");
    expect(seen("two\nlines, مرحبا")).toBe("two\nlines, مرحبا");
  });
  it("shows every letter that says something without being seen", () => {
    const hidden =
      "\ufe06 \u{e0101} \u200c \u200d \u034f \u115f \u1160 \u2800 \u17b4 \u3164 \uffa0 \ue000".split(" ");
    expect(hidden.filter((one) => seen(`roses${one}`) === `roses${one}`)).toEqual([]);
    expect(seen("roses\u200c\u200d\u200c")).toBe("roses⟨U+200C⟩⟨U+200D⟩⟨U+200C⟩");
  });
  it("leaves emoji and other writing as they are", () => {
    for (const text of [
      "❤\ufe0f",
      "👩\u200d🌾",
      "👩🏽\u200d🌾",
      "🏳\ufe0f\u200d🌈",
      "1\ufe0f\u20e3",
      "می\u200cروم",
      "क्\u200dष",
    ])
      expect(seen(text)).toBe(text);
    expect(seen("م\u200c\u200c\u200dر")).not.toBe("م\u200c\u200c\u200dر");
  });
  it("finds the words to notice exactly as they are written", () => {
    expect(pieces("Müller Café, inside", ["Café", "in"])).toEqual(["Müller ", "Café", ", inside"]);
    expect(pieces("a+b (a+b)", ["a+b"])).toEqual(["", "a+b", " (", "a+b", ")"]);
    expect(pieces("roses", [])).toEqual(["roses"]);
  });
  it("never shows two different things the same way", () => {
    const all = [true, "Yes", null, "Nothing", [], "", " ", "2026-12-24", day("2026-12-24")];
    const more = ["2026-12-24T10:00:00", "2026-12-24T10:00:07", "2026-12-24T10:00:07.5"];
    const shown = [...all, ...more].map(plain);
    expect(new Set(shown).size).toBe(shown.length);
    expect(labels(["to", "To", "due_date", "dueDate", "title"])).toEqual([
      "to",
      "To",
      "due_date",
      "dueDate",
      "Title",
    ]);
  });
  it("puts lists and groups into words", () => {
    expect(plain(["home", "garden"])).toBe("home, garden");
    expect(plain({ is_open: true, tags: [] })).toBe("Is open: Yes, Tags: An empty list");
    expect(inOneLine({ id: 13, title: "A\nB" }, { id: "Call the plumber" })).toBe(
      "Id: Call the plumber (13), Title: A B",
    );
  });
});
