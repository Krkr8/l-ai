/** Puts what is sent to a connector into words that a person can check at a glance. */
import { t } from "../words";

/** `due_date` and `dueDate` become "Due date". */
export function pretty(name: string): string {
  const words = name
    .replace(/([a-z\d])([A-Z])/g, "$1 $2")
    .replace(/[_\-.\s]+/g, " ")
    .trim();
  if (!words) return name;
  const small = words
    .split(" ")
    .map((word) => (/^[A-Z][a-z]+$/.test(word) ? word.toLowerCase() : word))
    .join(" ");
  return small.charAt(0).toUpperCase() + small.slice(1);
}

/** The name of a value, with everything in it that could be overlooked. */
export const label = (name: string) => seen(pretty(name));

/** The names of some values next to each other. Two that would look the same are shown as they are sent. */
export function labels(names: string[]): string[] {
  const nice = names.map(label);
  const simple = nice.map((name) => name.toLowerCase());
  return nice.map((name, at) =>
    simple.indexOf(simple[at] as string) === simple.lastIndexOf(simple[at] as string)
      ? name
      : seen(names[at] as string),
  );
}

const language = () => t("language.code");

/** A date with its weekday, so that a wrong one is noticed. Nothing when it isn't a date. */
export function day(text: string): string | undefined {
  const found =
    /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}(?:\.\d+)?))?(Z|[+-]\d{2}:?\d{2})?)?$/.exec(
      text,
    );
  if (!found) return undefined;
  const [, year, month, date, hour, minute, second, zone] = found;
  const then = new Date(
    Number(year),
    Number(month) - 1,
    Number(date),
    Number(hour ?? 12),
    Number(minute ?? 0),
  );
  // 30 February would silently become 2 March.
  if (then.getMonth() !== Number(month) - 1 || then.getDate() !== Number(date)) return undefined;
  const shown = new Intl.DateTimeFormat(language(), {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(then);
  if (hour === undefined) return shown;
  // The time as it is sent. Another zone than ours is said, not worked out.
  const exact = second && Number(second) ? `:${second}` : "";
  return `${shown}, ${hour}:${minute}${exact}${zone ? ` ${zone === "Z" ? "UTC" : `UTC${zone}`}` : ""}`;
}

const HIDDEN =
  /(?![\n\t])(?:[\p{Cc}\p{Cf}\p{Co}\p{Cn}\u2028\u2029\u115f\u1160\u2800\u3164\uffa0]|\u034f|[\u17b4\u17b5]|[\ufe00-\ufe0f]|[\u{e0100}-\u{e01ef}])/gu;
// Emoji are put together with some of them, and Persian and the languages of India are written with two of them.
const NEEDED = new RegExp(
  [
    String.raw`(?<=\p{Extended_Pictographic})\ufe0f`,
    String.raw`(?<=[\d#*])\ufe0f(?=\u20e3)`,
    String.raw`(?<=\p{Extended_Pictographic}[\ufe0f\u{1f3fb}-\u{1f3ff}]?)\u200d(?=\p{Extended_Pictographic})`,
    String.raw`(?<=[\p{Script=Arabic}\p{Script=Devanagari}\p{Script=Bengali}\p{Script=Tamil}\p{Script=Telugu}\p{Script=Kannada}\p{Script=Malayalam}\p{Script=Gujarati}\p{Script=Gurmukhi}\p{Script=Oriya}\p{Script=Sinhala}])[\u200c\u200d](?=[\p{L}\s.,]|$)`,
  ].join("|"),
  "gu",
);

/** Letters that nobody can see, but that a server can: they are made visible. Line breaks and tabs are fine. */
export function seen(text: string): string {
  if (text.search(HIDDEN) < 0) return text;
  const needed = new Set([...text.matchAll(NEEDED)].map((found) => found.index));
  return text.replace(HIDDEN, (letter, at: number) => {
    if (needed.has(at)) return letter;
    const code = (letter.codePointAt(0) as number).toString(16).toUpperCase().padStart(4, "0");
    return `⟨U+${code}⟩`;
  });
}

/** Cuts a text at the words that the person should notice. Every second piece is such a word. */
export function pieces(text: string, words: string[]): string[] {
  const parts = words
    .filter(Boolean)
    .sort((one, other) => other.length - one.length)
    .map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!parts.length) return [text];
  return text.split(new RegExp(`(?<![\\p{L}\\p{N}])(${parts.join("|")})(?![\\p{L}\\p{N}])`, "gu"));
}

/** Texts that would look like something else, such as the word "Yes", stand in quotes. */
function quoted(text: string): string {
  const others = [t("value.yes"), t("value.no"), t("value.nothing"), t("value.empty")];
  const like = others.includes(text.trim()) || /^\p{L}+, .*\d{4}/u.test(text.trim()) || !text.trim();
  return like ? `“${seen(text)}”` : seen(text);
}

export function plain(value: unknown): string {
  if (typeof value === "string") return day(value) ?? quoted(value);
  if (value === true) return t("value.yes");
  if (value === false) return t("value.no");
  if (value === null) return t("value.nothing");
  if (Array.isArray(value)) return value.length ? value.map(plain).join(", ") : t("value.empty");
  if (typeof value === "object") {
    const names = labels(Object.keys(value as object));
    return Object.values(value as object)
      .map((one, at) => `${names[at]}: ${plain(one)}`)
      .join(", ");
  }
  return String(value);
}

/** Everything in one line, for a step. */
export function inOneLine(input: Record<string, unknown>, meant: Record<string, string> = {}): string {
  const names = labels(Object.keys(input));
  return Object.entries(input)
    .map(
      ([name, value], at) =>
        `${names[at]}: ${meant[name] ? `${seen(meant[name])} (${plain(value)})` : plain(value)}`,
    )
    .join(", ")
    .replace(/\s+/g, " ");
}
