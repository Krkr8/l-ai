import { expect, test } from "vitest";
import { way } from "./Markdown";

test("a table, a list and a quote begin at the side of their first letter", () => {
  expect(way("الاسم Price")).toBe("rtl");
  expect(way("**Price** الاسم")).toBe("ltr");
  expect(way("12 $, «مصباح»")).toBe("rtl");
  expect(way("12 $")).toBeUndefined();
});
