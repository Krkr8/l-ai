import { describe, expect, it } from "vitest";
import { day, inOneLine, plain, pretty, seen } from "./values";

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
  it("puts lists and groups into words", () => {
    expect(plain(["home", "garden"])).toBe("home, garden");
    expect(plain({ is_open: true, tags: [] })).toBe("Is open: Yes, Tags: Nothing");
    expect(inOneLine({ id: 13, title: "A\nB" }, { id: "Call the plumber" })).toBe(
      "Id: Call the plumber (13), Title: A B",
    );
  });
});
