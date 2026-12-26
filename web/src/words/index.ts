import { useSyncExternalStore } from "react";
import { flushSync } from "react-dom";
import { later } from "../state/later";
import { en } from "./en";

export type Word = keyof typeof en;
/** A text that changes with its count. Languages have up to six forms for that. */
type Forms = Partial<Record<Intl.LDMLPluralRule, string>> & { other: string };
export type Words = Record<Word, string | Forms>;

/** The languages of the page, each by its own name. Only the one that is used is loaded. */
export const LANGUAGES = { en: "English", de: "Deutsch", ar: "العربية" };
type Spoken = keyof typeof LANGUAGES;
export type Language = Spoken | "system";
const load: Record<Spoken, () => Promise<Words>> = {
  en: async () => en,
  de: async () => (await later(() => import("./de"))).de,
  ar: async () => (await later(() => import("./ar"))).ar,
};

let words: Words = en;
let spoken: Spoken = "en";
let locale = "en";
let counting = new Intl.PluralRules("en");
let wanted = "";
const listeners = new Set<() => void>();

const isSpoken = (code: string): code is Spoken => code in LANGUAGES;

/** Changes the language of the page. `system`: the first of the person's languages that L-Ai speaks. */
export async function speak(language: Language): Promise<void> {
  const theirs = navigator.languages.length ? navigator.languages : ["en"];
  const chosen =
    language === "system" ? (theirs.map((one) => one.slice(0, 2)).find(isSpoken) ?? "en") : language;
  wanted = chosen;
  if (chosen === spoken && document.documentElement.lang === chosen) return;
  const loaded = await load[chosen]();
  if (wanted !== chosen) return; // another choice came in between
  words = loaded;
  spoken = chosen;
  // Months and clocks are written as they are where the person lives. Numbers look the same in every text.
  locale = `${theirs.find((one) => one.startsWith(`${chosen}-`)) ?? chosen}-u-nu-latn`;
  counting = new Intl.PluralRules(locale);
  const show = () => {
    document.documentElement.lang = chosen;
    document.documentElement.dir = chosen === "ar" ? "rtl" : "ltr";
    for (const listener of listeners) listener();
  };
  if (!listeners.size) return show();
  const change = () => inPlace(() => flushSync(show));
  if (!document.startViewTransition || document.hidden) return change();
  document.startViewTransition(change);
}

/** The whole page is made anew in the other language. What the person looks at and where they type stay the same. */
function inPlace(change: () => void) {
  const way = (element: Element): number[] =>
    element.parentElement
      ? [...way(element.parentElement), [...element.parentElement.children].indexOf(element)]
      : [];
  const find = (path: number[]) =>
    path.reduce<Element | undefined>((from, at) => from?.children[at], document.documentElement);
  const typing = document.activeElement && way(document.activeElement);
  const scrolled = [...document.querySelectorAll("*")]
    .filter((one) => one.scrollTop > 0)
    .map((one) => [way(one), one.scrollTop] as const);
  change();
  for (const [path, top] of scrolled) find(path)?.scrollTo({ top, behavior: "instant" });
  const now = typing && find(typing);
  if (now instanceof HTMLElement) now.focus({ preventScroll: true });
}

/** The language that the page speaks now. */
export const useLanguage = () =>
  useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
    () => spoken,
  );

/** For dates and numbers. */
export const language = () => locale;

const TO_THE_LEFT = /[\u0590-\u08ff\ufb1d-\ufefc]/;
const OTHER_WAY = { en: TO_THE_LEFT, de: TO_THE_LEFT, ar: /[A-Za-z\u00c0-\u02af]/ };

/** A name that is written the other way round must not mix with the text around it. */
const apart = (value: string) => (OTHER_WAY[spoken].test(value) ? `\u2068${value}\u2069` : value);

/** The text [name] in the chosen language, with `{values}` filled in. */
export function t(name: Word, values: Record<string, string | number> = {}): string {
  const found = words[name];
  const count = Number(values.count ?? values.seconds ?? 0);
  const text = typeof found === "string" ? found : (found[counting.select(count)] ?? found.other);
  const shown = (key: string, value: string | number = "") =>
    key === "count" && typeof value === "number" ? number(value) : String(value);
  return text.replace(/\{(\w+)\}/g, (_, key: string) => apart(shown(key, values[key])));
}

/** The words for a code from the engine, or for one it doesn't have words for yet. */
export function problem(code: string): string {
  const name = `problem.${code}`;
  return t(name in words ? (name as Word) : "problem.unknown");
}

/** The time for today, the day for everything before, or both. [seconds] as the engine counts them. */
export function when(seconds: number, exact = false): string {
  const then = new Date(seconds * 1000);
  const now = new Date();
  const today = then.toDateString() === now.toDateString();
  const year = then.getFullYear() === now.getFullYear();
  return new Intl.DateTimeFormat(locale, {
    ...(today ? {} : { day: "numeric", month: "short", ...(year ? {} : { year: "numeric" }) }),
    ...(today || exact ? { hour: "numeric", minute: "2-digit" } : {}),
  }).format(then);
}

/** For finding words: capitals and accents make no difference. */
export const simple = (text: string) => text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();

/** A number as it is written in the language of the page. */
export const number = (value: number) => new Intl.NumberFormat(locale).format(value);

/** The price of one reply can be far below a cent. */
export const dollars = (value: number) =>
  new Intl.NumberFormat(locale, {
    style: "currency",
    currency: "USD",
    ...(value > 0 && value < 0.01 ? { maximumSignificantDigits: 2 } : {}),
  }).format(value);

/** 0.43 as 43%. */
export const percent = (part: number) =>
  new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0 }).format(part);

/** The day and the time, however long ago. */
export const moment = (seconds: number) =>
  new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(seconds * 1000);

/** Only the day, with its year. */
export const day = (seconds: number) =>
  new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(seconds * 1000);

/** Such as 3.4 GB, counted like the makers of disks do. */
export function size(bytes: number, exact = 1): string {
  const [value, unit] =
    bytes >= 999_500_000
      ? [bytes / 1e9, "gigabyte"]
      : bytes >= 999_500 || bytes === 0
        ? [bytes / 1e6, "megabyte"]
        : [Math.max(1, bytes / 1e3), "kilobyte"];
  const digits = unit === "gigabyte" && value < 100 ? exact : 0;
  return new Intl.NumberFormat(locale, {
    style: "unit",
    unit,
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
    .format(value)
    .replace(" ", "\u00a0"); // a number and its unit stay on one line
}

/** Memory is counted in powers of two: 16 GB of it are 17.2 as [size] counts. [whole] is for how much there is, of
 * which the computer keeps a little for itself. */
export const gigabytes = (bytes: number, whole = false) =>
  size((whole ? Math.ceil(bytes / 2 ** 30 - 0.05) : bytes / 2 ** 30) * 1e9, whole ? 0 : 1);
