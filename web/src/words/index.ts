import { en } from "./en";

export type Word = keyof typeof en;
export type Words = Record<Word, string>;

const words: Words = en;

/** The text [name] in the chosen language, with `{values}` filled in. */
export function t(name: Word, values: Record<string, string | number> = {}): string {
  return words[name].replace(/\{(\w+)\}/g, (_, key: string) => String(values[key] ?? ""));
}

/** The words for a code from the engine, or for one it doesn't have words for yet. */
export function problem(code: string): string {
  const name = `problem.${code}`;
  return name in words ? words[name as Word] : t("problem.unknown");
}

/** The time for today, the day for everything before, or both. [seconds] as the engine counts them. */
export function when(seconds: number, exact = false): string {
  const then = new Date(seconds * 1000);
  const now = new Date();
  const today = then.toDateString() === now.toDateString();
  const year = then.getFullYear() === now.getFullYear();
  return new Intl.DateTimeFormat(words["language.code"], {
    ...(today ? {} : { day: "numeric", month: "short", ...(year ? {} : { year: "numeric" }) }),
    ...(today || exact ? { hour: "numeric", minute: "2-digit" } : {}),
  }).format(then);
}

/** The day and the time, however long ago. */
export const moment = (seconds: number) =>
  new Intl.DateTimeFormat(words["language.code"], { dateStyle: "medium", timeStyle: "short" }).format(
    seconds * 1000,
  );

/** Such as 3.4 GB, counted like the makers of disks do. */
export function size(bytes: number): string {
  const [value, unit] =
    bytes >= 999_500_000
      ? [bytes / 1e9, "gigabyte"]
      : bytes >= 999_500 || bytes === 0
        ? [bytes / 1e6, "megabyte"]
        : [Math.max(1, bytes / 1e3), "kilobyte"];
  const digits = unit === "gigabyte" && value < 100 ? 1 : 0;
  return new Intl.NumberFormat(words["language.code"], {
    style: "unit",
    unit,
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
}
