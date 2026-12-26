import { expect, test } from "vitest";
import { ar } from "./ar";
import { en } from "./en";
import { dollars, language, speak, t, type Word, type Words } from "./index";

const names = Object.keys(en) as Word[];
const forms = (list: Words, name: Word): string[] => {
  const found = list[name];
  return typeof found === "string" ? [found] : Object.values(found);
};
const holes = (text: string) => [...new Set(text.match(/\{\w+\}/g))].sort();

test("both languages have the same texts, with the same values in them", () => {
  expect(Object.keys(ar).sort()).toEqual([...names].sort());
  for (const name of names) {
    const there = holes(forms(en, name).join());
    for (const text of forms(ar, name)) {
      const here = holes(text);
      // One and two are words of their own in Arabic: "two files" needs no number.
      const missing = there.filter((one) => !here.includes(one) && one !== "{count}" && one !== "{seconds}");
      expect([name, missing, here.filter((one) => !there.includes(one))]).toEqual([name, [], []]);
    }
  }
});

test("a text that changes with its number has a form for a few and for more", () => {
  for (const name of names) {
    const found = ar[name];
    if (typeof found === "string") continue;
    for (const form of [found.few, found.many ?? found.other, found.other])
      expect([name, form]).toEqual([name, expect.stringMatching(/\{(count|seconds)\}/)]);
  }
});

test("nothing was left in English", () => {
  const same = names.filter(
    (name) =>
      forms(en, name).some((text) => /[a-z]{3}/.test(text.replace(/\{\w+\}/g, ""))) &&
      !forms(ar, name).every((text) => /[؀-ۿ]/.test(text)),
  );
  expect(same).toEqual([]);
});

test("the punctuation is Arabic", () => {
  const wrong = names.filter((name) => forms(ar, name).some((text) => /[؀-ۿ»}][?,;]/.test(text)));
  expect(wrong).toEqual([]);
});

test("names of the other direction stand apart, and numbers look the same everywhere", async () => {
  await speak("ar");
  expect(document.documentElement.dir).toBe("rtl");
  expect(t("settings.removed", { name: "Tasks" })).toContain("\u2068Tasks\u2069");
  expect(t("settings.removed", { name: "المهام" })).not.toContain("\u2068");
  expect(new Intl.NumberFormat(language()).format(42)).toBe("42");
  await speak("en");
  expect(document.documentElement.dir).toBe("ltr");
  expect(t("settings.removed", { name: "المهام" })).toContain("\u2068المهام\u2069");
});

test("large numbers are easier to read", async () => {
  await speak("en");
  expect(t("details.tokens", { count: 12_345 })).toBe("12,345 tokens");
  expect(t("details.tokens", { count: 1 })).toBe("1 token");
  expect([dollars(0.00125), dollars(0.4), dollars(12.34)]).toEqual(["$0.0013", "$0.40", "$12.34"]);
});
