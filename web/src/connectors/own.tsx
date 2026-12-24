/** The tools that L-Ai brings along, in the words of the page. */
import {
  AppWindow,
  BellRing,
  Calculator,
  CalendarDays,
  CloudSun,
  FileDown,
  Folder,
  Globe,
  MessagesSquare,
  MonitorCog,
  ScanEye,
  SquareTerminal,
} from "lucide-react";
import type { ReactNode } from "react";
import type { ActionData, ActionState, Connector } from "../state/types";
import { t, type Word } from "../words";

export type BuiltIn = NonNullable<Connector["built_in"]>;

export const iconOf = (one: BuiltIn, size: number): ReactNode => {
  const Icon = ICONS[one];
  return <Icon size={size} />;
};
const ICONS = {
  web: Globe,
  files: Folder,
  save: FileDown,
  reminders: BellRing,
  calendar: CalendarDays,
  chats: MessagesSquare,
  weather: CloudSun,
  sums: Calculator,
  computer: MonitorCog,
  screen: ScanEye,
  apps: AppWindow,
  programs: SquareTerminal,
};

const TOOLS: Record<string, Word> = {
  search_web: "own.search_web",
  read_page: "own.read_page",
  list_files: "own.list_files",
  search_files: "own.search_files",
  read_file: "own.read_file",
  save_file: "own.save_file",
  set_reminder: "own.set_reminder",
  list_reminders: "own.list_reminders",
  remove_reminder: "own.remove_reminder",
  look_at_calendar: "own.look_at_calendar",
  search_chats: "own.search_chats",
  read_chat: "own.read_chat",
  look_at_weather: "own.look_at_weather",
  work_out: "own.work_out",
  count_days: "own.count_days",
  look_at_computer: "own.look_at_computer",
  models_for_computer: "own.models_for_computer",
  look_at_screen: "own.look_at_screen",
  open_app: "own.open_app",
  control_media: "own.control_media",
  run_program: "own.run_program",
};

type Named = { connector?: string; tool: string };
export const isOwn = ({ connector }: { connector?: string | undefined }) =>
  connector?.startsWith("l-ai-") ?? false;
export const ownTitle = (one: Named) => {
  const word = isOwn(one) && TOOLS[one.tool];
  return word ? t(word) : undefined;
};
export const ownIcon = ({ connector = "" }: Named, size: number) => {
  const id = connector.replace("l-ai-", "");
  return id in ICONS ? iconOf(id as BuiltIn, size) : null;
};

/** Those that do something, or that ask each time: what stands on their card. */
const DO: Record<string, [ask: Word, done: Word, yes: Word]> = {
  save_file: ["own.ask_save", "own.did_save", "own.yes_save"],
  set_reminder: ["own.ask_remind", "own.did_remind", "action.yes"],
  remove_reminder: ["own.ask_forget", "own.did_forget", "action.yes_remove"],
  open_app: ["own.ask_open", "own.did_open", "own.yes_open"],
  control_media: ["own.ask_media", "own.did_media", "action.yes"],
  look_at_screen: ["own.ask_screen", "own.did_screen", "own.yes_look"],
  run_program: ["own.ask_run", "own.did_run", "own.yes_run"],
};

/** How it stands, or nothing when the words for every connector fit. */
export function ownOutcome(data: ActionData): string | undefined {
  const words = isOwn(data) && DO[data.tool];
  if (!words) return undefined;
  const states: Partial<Record<ActionState, Word>> = {
    asking: words[0],
    running: "own.running",
    done: words[1],
    refused: "own.refused",
    no: "action.no_change",
    dropped: "action.dropped_change",
  };
  const word = states[data.state];
  return word && t(word, { folder: data.folder ?? "" });
}

/** What stands on the button that lets it happen. */
export const ownYes = (data: ActionData) => (isOwn(data) ? DO[data.tool]?.[2] : undefined);

/** What a tool was asked, for a person: without the numbers that only the program needs. */
export function ownInput(data: Pick<ActionData, "input" | "meant">): Record<string, unknown> {
  const shown: [string, unknown][] = [];
  for (const [name, value] of Object.entries(data.input)) {
    const number = name === "id" || name === "chat_id";
    if (number && !data.meant?.[name]) continue;
    const word = VALUES[name];
    const said = (name === "what" || name === "repeat") && SAID[String(value)];
    shown.push([word ? t(word) : name, number ? data.meant?.[name] : said ? t(said) : value]);
  }
  return Object.fromEntries(shown);
}

const VALUES: Record<string, Word> = {
  query: "own.value_words",
  words: "own.value_words",
  address: "connect.address",
  folder: "own.folder",
  file: "own.value_file",
  part: "own.value_part",
  name: "connect.name",
  text: "own.value_text",
  day: "own.value_day",
  time: "own.value_time",
  in_minutes: "own.value_minutes",
  repeat: "own.value_repeat",
  id: "own.value_text",
  chat_id: "own.value_chat",
  from: "own.value_from",
  to: "own.value_to",
  start: "own.value_from",
  end: "own.value_to",
  place: "own.value_place",
  sum: "own.value_sum",
  days: "own.value_days",
  weeks: "own.value_weeks",
  months: "own.value_months",
  years: "own.value_years",
  what: "own.value_what",
  code: "own.value_code",
};

export const REPEATS: Record<string, Word> = {
  day: "own.every_day",
  weekday: "own.every_weekday",
  week: "own.every_week",
};
const SAID: Record<string, Word> = {
  ...REPEATS,
  play: "own.play",
  pause: "own.pause",
  next: "own.next",
  previous: "own.previous",
  louder: "own.louder",
  quieter: "own.quieter",
  mute: "own.mute",
  unmute: "own.unmute",
};
