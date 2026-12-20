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

const language = () => t("language.code");

/** A date with its weekday, so that a wrong one is noticed. Nothing when it isn't a date. */
export function day(text: string): string | undefined {
  const found =
    /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?$/.exec(text);
  if (!found) return undefined;
  const [, year, month, date, hour, minute, zone] = found;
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
  return `${shown}, ${hour}:${minute}${zone ? ` ${zone === "Z" ? "UTC" : `UTC${zone}`}` : ""}`;
}

/** Letters that nobody can see, but that a server can: they are made visible. Line breaks and tabs are fine. */
export function seen(text: string): string {
  return text.replace(/(?![\n\t\u200c\u200d])[\p{Cc}\p{Cf}\u2028\u2029\u3164\uffa0]/gu, (letter) => {
    const code = (letter.codePointAt(0) as number).toString(16).toUpperCase().padStart(4, "0");
    return `⟨U+${code}⟩`;
  });
}

export function plain(value: unknown): string {
  if (typeof value === "string") return day(value) ?? seen(value);
  if (value === true) return t("value.yes");
  if (value === false) return t("value.no");
  if (value === null) return t("value.nothing");
  if (Array.isArray(value)) return value.length ? value.map(plain).join(", ") : t("value.nothing");
  if (typeof value === "object")
    return Object.entries(value as object)
      .map(([name, one]) => `${pretty(name)}: ${plain(one)}`)
      .join(", ");
  return String(value);
}

/** Everything in one line, for a step. */
export const inOneLine = (input: Record<string, unknown>, meant: Record<string, string> = {}) =>
  Object.entries(input)
    .map(
      ([name, value]) =>
        `${pretty(name)}: ${meant[name] ? `${meant[name]} (${plain(value)})` : plain(value)}`,
    )
    .join(", ")
    .replace(/\s+/g, " ");
