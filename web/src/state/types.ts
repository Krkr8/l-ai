export type Part = {
  id: number;
  kind:
    | "text"
    | "quote"
    | "thought"
    | "step"
    | "note"
    | "file"
    | "suggestion"
    | "action"
    | "scheduled"
    | "facts";
  text: string;
  data: PartData | null;
};

/** What belongs to a part, by its kind: the state of a step, what a note is about, where a suggested line goes. */
import type { Language } from "../words";

export type PartData = {
  /** The message that a quote is from. */
  message?: string;
  what?: string;
  state?: "busy" | "done" | "failed" | "open" | "added" | "declined" | ActionState;
  name?: string;
  percent?: number;
  since?: number; // when what is said was looked up
  from?: string; // where a suggested line comes from, when it isn't what the person said
  heading?: string | null;
} & Partial<FileBrief>;

/** How a lookup or a change at a connector stands. Only `asking` waits for the person. */
export type ActionState =
  "asking" | "running" | "done" | "refused" | "unsure" | "not_sent" | "no" | "dropped" | "stopped";

/** A lookup or a change at a connector, with exactly the values that are or were sent. */
export type ActionData = {
  action: string;
  connector: string;
  where: string;
  tool: string;
  title: string;
  changes: boolean;
  input: Record<string, unknown>;
  state: ActionState;
  /** Whether something is gone afterwards. */
  removes?: boolean;
  /** What the connector says about the tool. */
  about?: string;
  /** Where a file is saved. */
  folder?: string;
  /** What the screen looked like, or what a connector sent. */
  pictures?: FileBrief[];
  /** Why a lookup doesn't just happen. */
  why?: {
    what: "not_asked" | "words" | "signs" | "elsewhere" | "unknown" | "unnamed" | "screen" | "program";
    words?: string[];
    from?: string;
  };
  /** When the same change was made the last time, if that isn't long ago. */
  again?: number;
  /** What some numbers stand for. */
  meant?: Record<string, string>;
  problem?: string;
};

/** What a message that came by itself belongs to. */
export type ScheduledData = {
  scheduled: string;
  name: string;
  /** The time it was meant for, as on the clock. None: the person asked for it. */
  slot: string | null;
  day: string;
};
/** What was found for it, put together without a model. */
export type FactsData = {
  groups: {
    what: "overdue" | "today" | "next" | "undated" | "done";
    count: number;
    entries: { title: string; from: string; time: string | null; day: string | null }[];
  }[];
  ahead: number;
  /** Why there are no words with it. Empty: there are. */
  why: string;
  /** Whether anything was looked up at all. */
  looked: boolean;
  texts: { from: string; text: string }[];
  trouble: { from: string; problem: string; connector?: string }[];
};

/** Values can be words for days, such as "in 3 days". Without a tool the engine chooses. */
export type WhatToLookUp = {
  connector: string;
  name: string;
  tool: string | null;
  values: Record<string, unknown> | null;
};
export type Schedule = {
  id: string;
  name: string;
  /** 0 is Monday. */
  days: number[];
  time: string;
  wish: string;
  lookups: WhatToLookUp[];
  ahead: 0 | 1 | 7;
  model: string | null;
  useful: number;
  on: boolean;
  example: string | null;
  next: string | null;
};

export type Activity = Omit<ActionData, "action" | "why" | "again" | "problem"> & {
  id: string;
  created: number;
  chat: string | null;
  chat_title: string | null;
  message: string | null;
};

export type Connector = {
  id: string;
  name: string;
  address: string;
  on: boolean;
  local_only: boolean;
  /** Whether it is only used when the person asks for a search. */
  only_asked: boolean;
  state: "ready" | "unseen" | "sign_in" | "problem";
  problem: string | null;
  /** Whether the person has looked at its tools at least once. */
  confirmed: boolean;
  signed: "no" | "yes" | "token";
  own_id: boolean;
  /** What the server calls itself. */
  server: string;
  mail: boolean;
  /** One of the tools that L-Ai brings along. */
  built_in:
    | "web"
    | "files"
    | "save"
    | "reminders"
    | "calendar"
    | "chats"
    | "weather"
    | "sums"
    | "computer"
    | "screen"
    | "apps"
    | "programs"
    | null;
  /** Where the files are that a model may read, or where it saves new ones. */
  folder?: string | null;
  /** Where the calendar comes from. The rest of its link is a secret. */
  link?: string | null;
  /** Whether what runs small programs is there, and how large it is. */
  ready?: boolean;
  size?: number;
  /** The search that the person added, which is used in the place of the built-in one. */
  instead?: string;
  count: number;
  changing: number;
  /** Tools that are new or have changed. */
  unseen: number;
  created: number;
  used: number | null;
};
export type ConnectorTool = {
  name: string;
  title: string;
  description: string;
  print: string;
  changes: boolean;
  on: boolean;
  state: "new" | "changed" | "ok";
  /** It says that it only reads, but its name sounds like more. */
  doubtful: boolean;
};

/** What was deleted and can still be restored, for as many days as are [left]. */
export type Deleted = { kind: "chat" | "project"; id: string; name: string; at: number; left: number };

/** A file that goes along with a message. */
export type FileBrief = {
  id: string;
  name: string;
  size: number;
  letters: number;
  kind: "text" | "pdf" | "image";
  width?: number;
  height?: number;
  pages?: number;
  /** Pages that are only pictures. */
  scans?: number;
};

/** The file that goes along with every chat. [base] names the state it is in. */
export type MainFile = {
  text: string;
  base: string;
  path: string;
  problem: "unreadable" | "too_big" | null;
  /** How much of a model's limit it takes. Nothing as long as nobody wrote into it. */
  tokens: number;
};
export type MainVersion = { id: number; by: string; when: number; size: number };

export type Project = {
  id: string;
  name: string;
  instructions: string;
  model: string | null;
  /** The connectors that its chats may use. Nothing chosen: all of them. */
  connectors: string[] | null;
  /** Every chat in it knows what they say. */
  files: FileBrief[];
};

/** A text cut into pieces, and whether each of them was searched for. */
export type Pieces = [string, boolean][];
export type Found = {
  chats: { id: string; pieces: Pieces }[];
  messages: {
    id: string;
    chat: string;
    title: string;
    role: "person" | "assistant";
    when: number;
    pieces: Pieces;
    marks: string[];
  }[];
  /** Each leads to its project, or to the message that it came with. */
  files: {
    file: string;
    name: string;
    title: string;
    project: string | null;
    chat: string | null;
    message: string | null;
    pieces: Pieces;
  }[];
  projects: { id: string; pieces: Pieces }[];
  main: { pieces: Pieces }[];
};

export type ReplyProblem = { kind: string; detail?: string; wait?: number | null; limit?: number };

export type Message = {
  id: string;
  chat: string;
  parent: string | null;
  role: "person" | "assistant";
  state: "writing" | "waiting" | "done" | "stopped" | "failed" | "interrupted";
  problem: ReplyProblem | null;
  model: string | null;
  created: number;
  /** What a reply took, as far as it is known: tokens, the seconds in which they were written, and dollars. */
  usage: { read?: number; written?: number; seconds?: number; cost?: number } | null;
  parts: Part[];
  versions: string[];
};

export type Chat = {
  id: string;
  title: string;
  project: string | null;
  model: string | null;
  /** Whether the model should think first. Nothing chosen: as it is usual for this kind of model. */
  think: boolean | null;
  pinned: boolean;
  /** Out of the list, because the person is done with it. */
  archived: boolean;
  updated: number;
  writing: boolean;
  /** Whether a change waits for the person's yes or no. */
  waiting: boolean;
  /** The chat that collects the scheduled messages. */
  today: boolean;
  /** It isn't kept: nobody finds it, and it is gone when it ends. */
  temporary: boolean;
};

export const STYLES = ["graphite", "onyx", "emerald", "burgundy", "petrol", "cognac"] as const;
export type Style = (typeof STYLES)[number];
export type Mode = "system" | "light" | "dark";
export const ZOOMS = [80, 90, 100, 110, 125, 150, 175, 200] as const;

export type Settings = {
  language: Language;
  style: Style;
  mode: Mode;
  /** How large the window of the desktop app shows everything, in percent. */
  zoom: (typeof ZOOMS)[number];
  name: string;
  welcomed: boolean;
  /** The model of new chats, as `source/model`. */
  model: string | null;
  graphics: "auto" | "vulkan" | "cuda" | "cpu";
  /** The language that is spoken into the microphone, or "auto". */
  speech: string;
  /** Which of the voices reads aloud. */
  voice: number;
  rest_after: 0 | 5 | 15 | 30 | 60;
  /** How many tokens of a chat a model on this computer holds. 0: as many as fit well. */
  room: 0 | 8192 | 16384 | 32768 | 65536 | 131072;
  models_folder: string | null;
  cloud_known: boolean;
  main_to_clouds: boolean;
  keys_in_file: boolean;
  /** Whether scheduled messages are announced on the desktop. */
  notify: boolean;
  /** The keys that bring the quick box, such as `Ctrl+Alt+Space`. */
  shortcut: string | null;
  keep_running: boolean;
  start_with_system: boolean;
  look_for_updates: boolean;
  /** Null: "L-Ai backups" in the person's documents. */
  backup_folder: string | null;
  weekly_backups: boolean;
};

/** Backups of this computer. Only known at the computer itself. */
export type Backup = {
  folder: string;
  /** When the last backup was made, in seconds. */
  last: number | null;
  /** Why the last weekly backup failed. */
  problem: string | null;
  busy: boolean;
  /** Whether the next ones open only with a password. */
  protected: boolean;
};

/** A text that the person uses again and again. */
export type Prompt = { id: string; name: string; text: string };

/** What a backup holds, before it is restored. */
export type Looked = {
  token: string;
  made_at: number;
  made_by: string;
  counts: Record<
    "chats" | "messages" | "projects" | "connectors" | "scheduled" | "reminders" | "prompts" | "files",
    number
  >;
  /** none: no main file in it. same: as here. take: the one here is empty. ask: both have something. */
  main: "none" | "same" | "take" | "ask";
};

/** What is in a file from another assistant, before its chats are added. */
export type Export = {
  token: string;
  /** ChatGPT, Claude, or both. */
  source: string;
  chats: number;
  messages: number;
  files: number;
  /** How many of the chats are here already. */
  here: number;
  /** How many are empty or can't be understood. */
  left: number;
  first: number | null;
  last: number | null;
};

/** What came of it. */
export type Brought = {
  chats: number;
  messages: number;
  files: number;
  /** Files that weren't in it or can't be read. */
  missing: number;
  stopped: boolean;
};

/** What the desktop app around the page said about itself. */
export type Desktop = {
  /** False in a browser. */
  here: boolean;
  tray: boolean;
  shortcut: "works" | "taken" | "off" | "impossible";
  start: "works" | "failed";
  /** What brings the quick box, for the desktop's own shortcuts. */
  command: string;
  update: {
    state: "unknown" | "looking" | "newest" | "unreachable" | "found" | "fetching" | "installing" | "failed";
    version?: string;
    notes?: string | null;
    by_hand?: boolean;
    part?: number;
    why?: "not_signed" | "unreachable" | "failed";
  };
  updated: boolean;
  /** Whether the engine records in the place of the window, which has no microphone on Linux. */
  microphone: boolean;
  /** Whether it also plays sound in the place of the window. */
  speaker: boolean;
};

/** What turns speech into words on the computer: whether it can, whether it was fetched, and how large it is. */
export type Speech = { can: boolean; ready: boolean; size: number };
/** The languages it can be told, besides "auto". The engine has the same list. */
export const SPOKEN = "en ar de es fr it pt nl tr fa ur hi ru uk pl sv zh ja ko".split(" ");

/** A device that was added with a code. */
export type Device = {
  id: string;
  name: string;
  added_at: number;
  seen_at: number | null;
  here: boolean;
  /** Whether it is connected without a relay in between. */
  straight: boolean;
};
export type Devices = {
  can: boolean;
  all: Device[];
  /** Whether a code is waiting for a new device. */
  awaiting: boolean;
  /** A relay of the person's own, or nothing. */
  relay: string;
  /** What this computer is called. */
  name: string;
};

/** The way in for the person's other devices, through their Tailscale network. */
export type Remote = {
  state:
    | "unknown"
    | "missing"
    | "stopped"
    | "signed_out"
    | "not_approved"
    | "tagged"
    | "no_names"
    | "off"
    | "on";
  busy: "" | "sign_in" | "connect" | "on" | "certificate";
  /** Of Tailscale, while it waits for a yes there. */
  page: string;
  name: string;
  owner: string;
  devices: string[];
  address: string;
  problem: { code: string; detail: string } | null;
};
/** Whether this L-Ai shows the one on another computer, and the version of the program on this one. */
export type AWindow = { to: string | null; version: string };

export type Model = {
  name: string;
  label: string;
  limit: number;
  sees: boolean;
  /** Whether what is written to it leaves this computer. */
  away: boolean;
  thinks?: boolean;
  path?: string;
  size?: number;
  missing?: boolean;
  /** Whether L-Ai downloaded the file, so that it may delete it too. */
  fetched?: boolean;
};
export type Source = {
  id: string;
  kind: string;
  name: string;
  address: string;
  models: Model[];
  has_key?: boolean;
};
/** A kind of source, and where to get a key and credit. */
export type Place = { kind: string; name: string; needs_key: boolean; keys: string; billing: string };

export type Download = {
  id: string;
  name: string;
  state: "waiting" | "running" | "checking" | "paused" | "failed" | "done" | "gone";
  got: number;
  size: number;
  speed: number;
  problem: { kind: string; need?: number; free?: number } | null;
};
/** The model file that is in the memory of this computer. */
export type Local = {
  state: "off" | "starting" | "ready";
  model: string | null;
  paused: boolean;
  on_card: "" | "all" | "part" | "none";
  limit: number;
  /** The message that it writes now. The others wait. */
  answering: string | null;
};
export type Offer = {
  id: string;
  name: string;
  maker: string;
  licence: string;
  page: string;
  size: number;
  fits: "card" | "memory" | "slow" | "no";
};
export type Computer = {
  memory: number;
  cards: { name: string; memory: number; maker: string }[];
  disk_free: number;
  suggested: string | null;
  offers: Offer[];
  folder: string;
  running: string[];
};

/** What L-Ai itself takes of the computer right now, in bytes, and how much of its card is at work, in percent. */
export type Used = {
  memory: { used: number; all: number };
  /** Without memory of its own ([all] is 0), it shares the computer's. What can't be told is null. */
  card: { name: string; used: number | null; all: number; load: number | null } | null;
};

/** A reminder of the person. */
export type Reminder = {
  id: number;
  text: string;
  /** As on the clock of the computer. */
  at: string;
  again: "" | "day" | "weekday" | "week";
  chat: string | null;
  /** Its time has come, and nobody has said yet that they read it. */
  told: boolean;
};

export type State = {
  version: string;
  /** Whether this page is on the computer that L-Ai runs on. */
  here: boolean;
  remote: Remote;
  devices: Devices;
  window: AWindow;
  chats: Chat[];
  projects: Project[];
  main: MainFile;
  connectors: Connector[];
  scheduled: Schedule[];
  reminders: Reminder[];
  prompts: Prompt[];
  speech: Speech;
  /** What reads aloud, in the same way. */
  voice: Speech;
  desktop: Desktop;
  settings: Settings;
  sources: Source[];
  places: Place[];
  local: Local;
  downloads: Download[];
  backup: Backup | null;
  /** How many chats from another assistant were added so far, while that goes on. */
  importing: { done: number; of: number } | null;
  /** The data couldn't be read at the start, and was kept aside. */
  damaged: { at: number; kept: string } | null;
  now: string;
};

/** The next message, written while a reply was being written. */
export type Ahead = {
  text: string;
  files: FileBrief[];
  quotes: { message: string; text: string; about: string }[];
};

export type Opened = { chat: Chat; messages: Message[]; ahead: Ahead | null; now: string };

export type Event =
  | { kind: "anew" }
  | { kind: "chat"; chat: Chat }
  | { kind: "chat_gone"; chat: string }
  | { kind: "chats"; chats: Chat[]; gone: string[] }
  | { kind: "project"; project: Project }
  | { kind: "project_gone"; project: string }
  | { kind: "main"; main: MainFile }
  | { kind: "settings"; settings: Settings }
  | { kind: "sources"; sources: Source[] }
  | { kind: "connectors"; connectors: Connector[] }
  | { kind: "scheduled"; scheduled: Schedule[] }
  | { kind: "reminders"; reminders: Reminder[] }
  | { kind: "prompts"; prompts: Prompt[] }
  | { kind: "speech"; speech: Speech }
  | { kind: "voice"; voice: Speech }
  | { kind: "desktop"; desktop: Desktop }
  | { kind: "remote"; remote: Remote }
  | { kind: "devices"; devices: Devices }
  | { kind: "backup"; backup: Backup }
  | { kind: "importing"; importing: State["importing"] }
  | { kind: "own_settings"; settings: Partial<Settings> }
  | { kind: "reload" }
  | { kind: "local"; local: Local }
  | { kind: "download"; download: Download }
  | { kind: "ahead"; chat: string; ahead: Ahead | null }
  | { kind: "path"; chat: string; messages: Message[] }
  | { kind: "message"; chat: string; message: Message }
  | { kind: "part"; chat: string; message: string; part: Part }
  | { kind: "text"; chat: string; message: string; part: number; text: string };
