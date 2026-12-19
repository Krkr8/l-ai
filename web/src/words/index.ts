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
