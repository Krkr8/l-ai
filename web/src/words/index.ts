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

/** Such as 3.4 GB, counted like the makers of disks do. */
export function size(bytes: number): string {
  const [value, unit] = bytes >= 999_500_000 ? [bytes / 1e9, "gigabyte"] : [bytes / 1e6, "megabyte"];
  const digits = unit === "gigabyte" && value < 100 ? 1 : 0;
  return new Intl.NumberFormat(words["language.code"], {
    style: "unit",
    unit,
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
}
