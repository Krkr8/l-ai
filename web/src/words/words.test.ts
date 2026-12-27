import { expect, test } from "vitest";
import * as phone from "../../phone/words";
import { ar } from "./ar";
import { de } from "./de";
import { en } from "./en";
import { dollars, LANGUAGES, language, size, speak, t, type Word, type Words, when } from "./index";

const names = Object.keys(en) as Word[];
const others = { ar, de };
const forms = (list: Words, name: Word): string[] => {
  const found = list[name];
  return typeof found === "string" ? [found] : Object.values(found);
};
const holes = (text: string) => [...new Set(text.match(/\{\w+\}/g))].sort();

test("every language is tested here", () => {
  expect(Object.keys(LANGUAGES).sort()).toEqual(["en", ...Object.keys(others)].sort());
});

test.each(Object.entries(others))("%s has the same texts, with the same values in them", (_, words) => {
  expect(Object.keys(words).sort()).toEqual([...names].sort());
  for (const name of names) {
    const there = holes(forms(en, name).join());
    for (const text of forms(words, name)) {
      const here = holes(text);
      // One and two are words of their own in Arabic: "two files" needs no number.
      const missing = there.filter((one) => !here.includes(one) && one !== "{count}" && one !== "{seconds}");
      expect([name, missing, here.filter((one) => !there.includes(one))]).toEqual([name, [], []]);
    }
  }
});

test("a text that changes with its number has a form for a few and for more", () => {
  for (const name of names) {
    const arabic = ar[name];
    if (typeof arabic !== "string")
      for (const form of [arabic.few, arabic.many ?? arabic.other, arabic.other])
        expect([name, form]).toEqual([name, expect.stringMatching(/\{(count|seconds)\}/)]);
    const german = de[name];
    if (typeof german === "string") continue;
    expect([name, Object.keys(german)]).toEqual([name, ["one", "other"]]);
    expect([name, german.other]).toEqual([name, expect.stringMatching(/\{(count|seconds)\}/)]);
  }
});

test("nothing was left in English", () => {
  const same = names.filter(
    (name) =>
      forms(en, name).some((text) => /[a-z]{3}/.test(text.replace(/\{\w+\}/g, ""))) &&
      !forms(ar, name).every((text) => /[؀-ۿ]/.test(text)),
  );
  expect(same).toEqual([]);
  // Some words are the same in German, as "Name" and "Download". A sentence never is.
  const alike = names.filter(
    (name) =>
      forms(en, name).join() === forms(de, name).join() && forms(en, name).join().split(" ").length > 3,
  );
  expect(alike).toEqual([]);
  expect(
    names.filter((name) => forms(de, name).some((text) => /\b(?:the|and|your|with|this)\b/i.test(text))),
  ).toEqual([]);
});

test("the punctuation is that of the language", () => {
  const wrong = names.filter((name) => forms(ar, name).some((text) => /[؀-ۿ»}][?,;]/.test(text)));
  expect(wrong).toEqual([]);
  const german = [...names.flatMap((name) => forms(de, name)), ...Object.values(phone.de)];
  expect(german.filter((text) => /["'”—«»]|“[\p{L}{]/u.test(text))).toEqual([]);
  expect(german.filter((text) => text.split("„").length !== text.split("“").length)).toEqual([]);
});

test("the page of the phone has the same texts too", () => {
  for (const words of [phone.ar, phone.de]) {
    expect(Object.keys(words)).toEqual(Object.keys(phone.en));
    for (const [name, text] of Object.entries(phone.en))
      expect([name, holes(words[name as keyof typeof phone.en])]).toEqual([name, holes(text)]);
  }
});

test("names of the other direction stand apart, and numbers look the same everywhere", async () => {
  await speak("ar");
  expect(document.documentElement.dir).toBe("rtl");
  expect(t("settings.removed", { name: "Tasks" })).toContain("\u2068Tasks\u2069");
  expect(t("settings.removed", { name: "المهام" })).not.toContain("\u2068");
  expect(new Intl.NumberFormat(language()).format(42)).toBe("42");
  for (const other of ["de", "en"] as const) {
    await speak(other);
    expect(document.documentElement.dir).toBe("ltr");
    expect(t("settings.removed", { name: "المهام" })).toContain("\u2068المهام\u2069");
    expect(t("settings.removed", { name: "Tasks" })).not.toContain("\u2068");
  }
});

test("large numbers are easier to read", async () => {
  await speak("en");
  expect(t("details.tokens", { count: 12_345 })).toBe("12,345 tokens");
  expect(t("details.tokens", { count: 1 })).toBe("1 token");
  expect([dollars(0.00125), dollars(0.4), dollars(12.34)]).toEqual(["$0.0013", "$0.40", "$12.34"]);
});

test("numbers and times are written as in German", async () => {
  await speak("de");
  expect(t("details.tokens", { count: 12_345 })).toBe("12.345 Token");
  expect(dollars(12.34)).toMatch(/^12,34\s\$$/);
  expect(size(3.4e9)).toMatch(/^3,4\sGB$/);
  expect(when(new Date().setHours(17, 30) / 1000)).toBe("17:30");
  expect(t("import.done", { count: 1 })).toBe("1 Chat hinzugefügt.");
  expect(t("import.done", { count: 0 })).toBe("0 Chats hinzugefügt.");
  await speak("en");
});
