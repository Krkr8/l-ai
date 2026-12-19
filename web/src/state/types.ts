export type Part = {
  id: number;
  kind: "text" | "thought" | "step" | "note";
  text: string;
  data: StepData | null;
};

export type StepData = { what: string; state?: "busy" | "done" | "failed" };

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
  pinned: boolean;
  updated: number;
  writing: boolean;
};

export const STYLES = ["graphite", "onyx", "emerald", "burgundy", "petrol", "cognac"] as const;
export type Style = (typeof STYLES)[number];
export type Mode = "system" | "light" | "dark";

export type Settings = { style: Style; mode: Mode; name: string };

export type State = { version: string; chats: Chat[]; settings: Settings; now: string };

export type Opened = { chat: Chat; messages: Message[]; now: string };

export type Event =
  | { kind: "anew" }
  | { kind: "chat"; chat: Chat }
  | { kind: "chat_gone"; chat: string }
  | { kind: "settings"; settings: Settings }
  | { kind: "path"; chat: string; messages: Message[] }
  | { kind: "message"; chat: string; message: Message }
  | { kind: "part"; chat: string; message: string; part: Part }
  | { kind: "text"; chat: string; message: string; part: number; text: string };
