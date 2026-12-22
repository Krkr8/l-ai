/** The words for days and times of scheduled messages. */
import { language, t } from "../words";

/** Monday is 0, as the engine counts. 5 January 2026 was one. */
const someDay = (weekday: number) => new Date(2026, 0, 5 + weekday);

export const weekday = (number: number, width: "long" | "short" | "narrow" = "long") =>
  new Intl.DateTimeFormat(language(), { weekday: width }).format(someDay(number));

/** The days in the order in which a week goes where the person lives. */
export function week(): number[] {
  type Weeks = { getWeekInfo?: () => { firstDay: number }; weekInfo?: { firstDay: number } };
  const about = new Intl.Locale(language()) as Intl.Locale & Weeks;
  const first = ((about.getWeekInfo?.() ?? about.weekInfo)?.firstDay ?? 1) - 1;
  return [0, 1, 2, 3, 4, 5, 6].map((day) => (day + first) % 7);
}

export function daysInWords(days: number[]): string {
  const all = [...days].sort().join("");
  if (all === "0123456") return t("schedule.every_day");
  const names = week().filter((day) => days.includes(day));
  const [first = 0, last = 0] = [names[0], names.at(-1)];
  if (names.length === 5 && (last - first + 7) % 7 === 4)
    return t("schedule.weekdays", { from: weekday(first), to: weekday(last) });
  return new Intl.ListFormat(language(), { type: "conjunction" }).format(
    names.map((day) => weekday(day, names.length > 2 ? "short" : "long")),
  );
}

/** 07:30 as people write it here. */
export function clock(time: string): string {
  const [hour = 0, minute = 0] = time.split(":").map(Number);
  return new Intl.DateTimeFormat(language(), { hour: "numeric", minute: "2-digit" }).format(
    new Date(2026, 0, 5, hour, minute),
  );
}

/** What somebody typed as a time. Some systems have no field for it, so it can be written in many ways. */
export function readTime(text: string): string | undefined {
  // Arabic keyboards have numbers of their own.
  const typed = text
    .replace(/[\u200e\u200f\u061c]/g, "")
    .replace(/[٠-٩]/g, (one) => String("٠١٢٣٤٥٦٧٨٩".indexOf(one)));
  const found =
    /^\s*(\d{1,2})(?:\s*[:.\sh]?\s*(\d{2}))?\s*([ap](?:\.?m\.?)?|ص|م|صباح[اً]+|مساء[ً]?)?\s*$/i.exec(typed);
  if (!found) return undefined;
  let hour = Number(found[1]);
  const minute = Number(found[2] ?? 0);
  const half = found[3]?.toLowerCase();
  if (half && (hour < 1 || hour > 12)) return undefined;
  if (half) hour = (hour % 12) + (half.startsWith("p") || half.startsWith("م") ? 12 : 0);
  if (hour > 23 || minute > 59) return undefined;
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

const midnight = (text: string) => {
  const [year = 0, month = 1, day = 1] = text.slice(0, 10).split("-").map(Number);
  return new Date(year, month - 1, day);
};
const apart = (one: Date, other: Date) =>
  Math.round(
    (Date.UTC(one.getFullYear(), one.getMonth(), one.getDate()) -
      Date.UTC(other.getFullYear(), other.getMonth(), other.getDate())) /
      86_400_000,
  );

/** The day [later] days after [day], written the same way. */
export function dayAfter(day: string, later: number): string {
  const then = midnight(day);
  then.setDate(then.getDate() + later);
  const two = (number: number) => String(number).padStart(2, "0");
  return `${then.getFullYear()}-${two(then.getMonth() + 1)}-${two(then.getDate())}`;
}

/** A day as seen from [today]: "yesterday", "Friday", "3 March". */
export function dayFrom(day: string, today: string): string {
  const then = midnight(day);
  const now = midnight(today);
  const days = apart(then, now);
  if (Math.abs(days) < 2)
    return new Intl.RelativeTimeFormat(language(), { numeric: "auto" }).format(days, "day");
  if (days > 0 && days < 7) return new Intl.DateTimeFormat(language(), { weekday: "long" }).format(then);
  const year = then.getFullYear() === now.getFullYear() ? {} : ({ year: "numeric" } as const);
  return new Intl.DateTimeFormat(language(), { day: "numeric", month: "short", ...year }).format(then);
}

export const wholeDay = (day: string) =>
  new Intl.DateTimeFormat(language(), { weekday: "long", day: "numeric", month: "long" }).format(
    midnight(day),
  );

/** When it comes next, such as "tomorrow at 07:30". */
export function nextTime(slot: string, now = new Date()): string {
  const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  return t("schedule.at", { day: dayFrom(slot, today), time: clock(slot.slice(11, 16)) });
}
