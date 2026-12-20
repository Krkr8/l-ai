export type Part = {
  id: number;
  kind: "text" | "thought" | "step" | "note" | "file" | "suggestion";
  text: string;
  data: PartData | null;
};

/** What belongs to a part, by its kind: the state of a step, what a note is about, where a suggested line goes. */
export type PartData = {
  what?: string;
  state?: "busy" | "done" | "failed" | "open" | "added" | "declined";
  name?: string;
  percent?: number;
  heading?: string | null;
} & Partial<FileBrief>;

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

export type Project = { id: string; name: string; instructions: string; model: string | null };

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
  projects: { id: string; pieces: Pieces }[];
  main: { pieces: Pieces }[];
};

export type ReplyProblem = { kind: string; detail?: string; wait?: number | null; limit?: number };

export type Message = {
  id: string;
  chat: string;
  parent: string | null;
  role: "person" | "assistant";
  state: "writing" | "done" | "stopped" | "failed" | "interrupted";
  problem: ReplyProblem | null;
  model: string | null;
  created: number;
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
  updated: number;
  writing: boolean;
};

export const STYLES = ["graphite", "onyx", "emerald", "burgundy", "petrol", "cognac"] as const;
export type Style = (typeof STYLES)[number];
export type Mode = "system" | "light" | "dark";

export type Settings = {
  style: Style;
  mode: Mode;
  name: string;
  welcomed: boolean;
  /** The model of new chats, as `source/model`. */
  model: string | null;
  graphics: "auto" | "vulkan" | "cuda" | "cpu";
  rest_after: 0 | 5 | 15 | 30 | 60;
  models_folder: string | null;
  cloud_known: boolean;
  main_to_clouds: boolean;
  keys_in_file: boolean;
};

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

export type State = {
  version: string;
  chats: Chat[];
  projects: Project[];
  main: MainFile;
  settings: Settings;
  sources: Source[];
  places: Place[];
  local: Local;
  downloads: Download[];
  now: string;
};

export type Opened = { chat: Chat; messages: Message[]; now: string };

export type Event =
  | { kind: "anew" }
  | { kind: "chat"; chat: Chat }
  | { kind: "chat_gone"; chat: string }
  | { kind: "project"; project: Project }
  | { kind: "project_gone"; project: string }
  | { kind: "main"; main: MainFile }
  | { kind: "settings"; settings: Settings }
  | { kind: "sources"; sources: Source[] }
  | { kind: "local"; local: Local }
  | { kind: "download"; download: Download }
  | { kind: "path"; chat: string; messages: Message[] }
  | { kind: "message"; chat: string; message: Message }
  | { kind: "part"; chat: string; message: string; part: Part }
  | { kind: "text"; chat: string; message: string; part: number; text: string };
