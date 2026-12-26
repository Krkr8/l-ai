/**
 * Everything the page knows. It is a copy of what the engine has, kept up to date by numbered events.
 *
 * A chat is loaded once and then follows the events like the rest, so going back to it is instant.
 */
import { useSyncExternalStore } from "react";
import { ask, Problem } from "./api";
import type { Ahead, Chat, Download, Event, Message, Opened, Project, State } from "./types";
import { type Listening, listenTo } from "./way";

type Talk = { messages: Message[]; ahead: Ahead | null; since: number };

export type Known = Omit<State, "now"> & {
  loaded: boolean;
  /** Whether the engine can be reached right now. */
  connected: boolean;
  /** Since when nothing answers. */
  lost: number;
  /** How many chats and projects were deleted while the page was open. */
  gone: number;
  talks: Record<string, Talk>;
};

const KEPT = 30;

let known: Known = {
  loaded: false,
  connected: true,
  lost: 0,
  gone: 0,
  version: "",
  here: true,
  remote: {
    state: "unknown",
    busy: "",
    page: "",
    name: "",
    owner: "",
    devices: [],
    address: "",
    problem: null,
  },
  window: { to: null, version: "" },
  chats: [],
  projects: [],
  main: { text: "", base: "", path: "", problem: null, tokens: 0 },
  settings: {
    language: "system",
    style: "graphite",
    mode: "system",
    zoom: 100,
    name: "L-Ai",
    welcomed: true,
    model: null,
    graphics: "auto",
    speech: "auto",
    voice: 0,
    rest_after: 15,
    room: 0,
    models_folder: null,
    cloud_known: false,
    main_to_clouds: false,
    keys_in_file: false,
    notify: true,
    shortcut: null,
    keep_running: true,
    start_with_system: false,
    look_for_updates: true,
    backup_folder: null,
    weekly_backups: false,
  },
  desktop: {
    here: false,
    tray: false,
    shortcut: "off",
    start: "works",
    command: "",
    update: { state: "unknown" },
    updated: false,
    microphone: false,
    speaker: false,
  },
  connectors: [],
  scheduled: [],
  reminders: [],
  prompts: [],
  devices: { can: false, all: [], awaiting: false, relay: "", name: "" },
  speech: { can: false, ready: false, size: 0 },
  voice: { can: false, ready: false, size: 0 },
  sources: [],
  places: [],
  local: { state: "off", model: null, paused: false, on_card: "", limit: 0, answering: null },
  downloads: [],
  backup: null,
  importing: null,
  damaged: null,
  talks: {},
};
const listeners = new Set<() => void>();
const loading = new Map<string, Promise<void>>();
/** What happened lately. A snapshot can arrive later than events that are newer than it. */
let recent: { number: number; event: Event }[] = [];
const RECENT = 4000;
let used: string[] = [];
let stream: Listening | undefined;
let last = "";

export function get(): Known {
  return known;
}

function set(changes: Partial<Known>) {
  known = { ...known, ...changes };
  for (const listener of listeners) listener();
}

export const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};

/** Follows one piece of what is known. [pick] has to return the same object as long as nothing changed. */
export function useKnown<T>(pick: (known: Known) => T): T {
  return useSyncExternalStore(subscribe, () => pick(known));
}

/** Whether this page is at the computer that L-Ai runs on. Keys, connectors and folders are changed only there. */
export const useHere = () => useKnown((known) => known.here);
/** Whether this page belongs to the desktop app on this computer, and not to a phone or a browser. */
export const useDesktop = () =>
  useKnown((known) => known.desktop.here && (known.here || known.window.to !== null));

const lose = () => known.connected && set({ connected: false, lost: Date.now() });

const numberOf = (now: string) => Number(now.slice(now.indexOf("-") + 1));

export async function start(): Promise<void> {
  try {
    const { now, ...state } = await ask<State>("GET", "/state", undefined, { patience: 4 * PATIENCE });
    // Another version since then, perhaps on the other computer. This page can't read what that one says.
    if (known.loaded && state.version !== known.version) return location.reload();
    last = now;
    recent = [];
    set({ ...state, loaded: true, connected: true, talks: {} });
    const open = used[0];
    used = [];
    if (open) void load(open);
    listen();
  } catch {
    lose();
    setTimeout(start, 1000);
  }
}

/** How long a computer may take to answer before the page says that it doesn't, and asks again. */
const PATIENCE = 5000;
let waiting: ReturnType<typeof setTimeout> | undefined;

function listen(patience = PATIENCE) {
  stream?.close();
  stream = listenTo(`/api/events?after=${encodeURIComponent(last)}`);
  // A sleeping computer doesn't refuse, it only never answers. That holds for what the browser tries by itself too.
  const wait = () => {
    clearTimeout(waiting);
    waiting = setTimeout(() => {
      lose();
      listen(Math.min(patience * 1.5, 4 * PATIENCE));
    }, patience);
  };
  wait();
  stream.onopen = () => {
    clearTimeout(waiting);
    if (!known.connected) set({ connected: true });
  };
  stream.onmessage = (message) => {
    last = message.lastEventId;
    const event = JSON.parse(message.data) as Event;
    if (event.kind === "anew") {
      stream?.close();
      void start();
    } else take(numberOf(last), event);
  };
  stream.onerror = () => {
    lose();
    wait();
    // The browser tries again by itself, unless the engine answered with a refusal.
    if (stream?.readyState === EventSource.CLOSED) {
      clearTimeout(waiting);
      setTimeout(start, 1000);
    }
  };
}

/** Phones cut the connection when they sleep and don't always notice on waking up. */
export function wake() {
  if (known.loaded && document.visibilityState === "visible") listen();
}

function take(number: number, event: Event) {
  recent.push({ number, event });
  if (recent.length > 2 * RECENT) recent = recent.slice(-RECENT);
  switch (event.kind) {
    case "settings":
      return set({ settings: event.settings });
    case "sources":
      return set({ sources: event.sources });
    case "connectors":
      return set({ connectors: event.connectors });
    case "scheduled":
      return set({ scheduled: event.scheduled });
    case "reminders":
      return set({ reminders: event.reminders });
    case "prompts":
      return set({ prompts: event.prompts });
    case "speech":
      return set({ speech: event.speech });
    case "voice":
      return set({ voice: event.voice });
    case "desktop":
      return set({ desktop: event.desktop });
    case "devices":
      return set({ devices: event.devices });
    case "remote":
      return set({ remote: event.remote });
    case "backup":
      return known.backup ? set({ backup: event.backup }) : undefined; // not for other devices
    case "importing":
      return known.here ? set({ importing: event.importing }) : undefined;
    case "own_settings": // from this computer, while everything else comes from another one
      return set({ settings: { ...known.settings, ...event.settings } });
    case "reload":
      return location.reload();
    case "local":
      return set({ local: event.local });
    case "main":
      return set({ main: event.main });
    case "project":
      return set({ projects: withProject(known.projects, event.project) });
    case "project_gone":
      return set({
        projects: known.projects.filter((one) => one.id !== event.project),
        gone: known.gone + 1,
      });
    case "download":
      return set({ downloads: withDownload(known.downloads, event.download) });
    case "chat":
      return set({ chats: withChat(known.chats, event.chat) });
    case "chats": {
      const talks = Object.fromEntries(
        Object.entries(known.talks).filter(([chat]) => !event.gone.includes(chat)),
      );
      return set({
        chats: event.chats.reduce(withChat, known.chats).filter((chat) => !event.gone.includes(chat.id)),
        talks,
        gone: known.gone + (event.gone.length ? 1 : 0),
      });
    }
    case "chat_gone": {
      const { [event.chat]: _, ...talks } = known.talks;
      return set({
        chats: known.chats.filter((chat) => chat.id !== event.chat),
        talks,
        gone: known.gone + 1,
      });
    }
    case "anew":
      return;
  }
  const talk = known.talks[event.chat];
  if (!talk || number <= talk.since) return;
  if (event.kind === "ahead")
    return set({ talks: { ...known.talks, [event.chat]: { ...talk, ahead: event.ahead } } });
  const messages = apply(talk.messages, event);
  if (messages !== talk.messages) set({ talks: { ...known.talks, [event.chat]: { ...talk, messages } } });
}

function withProject(all: Project[], one: Project): Project[] {
  const others = all.filter((other) => other.id !== one.id);
  return [...others, one].sort((a, b) => a.name.localeCompare(b.name));
}

function withDownload(all: Download[], one: Download): Download[] {
  if (one.state === "done" || one.state === "gone") return all.filter((other) => other.id !== one.id);
  return all.some((other) => other.id === one.id)
    ? all.map((other) => (other.id === one.id ? one : other))
    : [...all, one];
}

function withChat(chats: Chat[], chat: Chat): Chat[] {
  const others = chats.filter((one) => one.id !== chat.id);
  const at = others.findIndex((one) => !one.pinned && one.updated <= chat.updated);
  if (chat.pinned) {
    const old = chats.findIndex((one) => one.id === chat.id && one.pinned);
    const place = old >= 0 ? old : others.filter((one) => one.pinned).length;
    return [...others.slice(0, place), chat, ...others.slice(place)];
  }
  return at < 0 ? [...others, chat] : [...others.slice(0, at), chat, ...others.slice(at)];
}

/** What a chat looks like after an event. Messages that didn't change stay the same objects. */
export function apply(messages: Message[], event: Event): Message[] {
  if (event.kind === "path") {
    const old = new Map(messages.map((message) => [message.id, message]));
    return event.messages.map((message) => {
      const before = old.get(message.id);
      return before && JSON.stringify(before) === JSON.stringify(message) ? before : message;
    });
  }
  if (event.kind === "message") {
    const at = messages.findIndex((message) => message.id === event.message.id);
    return at < 0
      ? [...messages, event.message]
      : messages.map((message, index) => (index === at ? event.message : message));
  }
  if (event.kind !== "part" && event.kind !== "text") return messages;
  // It is nearly always the last one.
  const at = messages.findLastIndex((message) => message.id === event.message);
  const message = messages[at];
  if (!message) return messages;
  let parts: Message["parts"];
  if (event.kind === "text") {
    parts = message.parts.map((part) =>
      part.id === event.part ? { ...part, text: part.text + event.text } : part,
    );
  } else {
    const known = message.parts.some((part) => part.id === event.part.id);
    parts = known
      ? message.parts.map((part) => (part.id === event.part.id ? event.part : part))
      : [...message.parts, event.part];
  }
  const changed = messages.slice();
  changed[at] = { ...message, parts };
  return changed;
}

/** Makes sure a chat is there. Call it early, for example when the pointer comes near. */
export function load(chat: string): Promise<void> {
  used = [chat, ...used.filter((one) => one !== chat)];
  if (known.talks[chat]) return Promise.resolve();
  const already = loading.get(chat);
  if (already) return already;
  const done = (async () => {
    try {
      keep(await ask<Opened>("GET", `/chats/${chat}`));
    } finally {
      loading.delete(chat);
    }
  })();
  loading.set(chat, done);
  return done;
}

/** Puts a snapshot in place, and what happened since on top of it. */
export function keep(opened: Opened) {
  const { id } = opened.chat;
  let { chat, messages, ahead } = opened;
  let since = numberOf(opened.now);
  for (const { number, event } of recent) {
    if (number <= since) continue;
    if (event.kind === "chat_gone" && event.chat === id) return;
    if (event.kind === "chat" && event.chat.id === id) chat = event.chat;
    if (event.kind === "ahead" && event.chat === id) ahead = event.ahead;
    if ("chat" in event && event.chat === id) {
      messages = apply(messages, event);
      since = number;
    }
  }
  const talks = { ...known.talks, [id]: { messages, ahead, since } };
  for (const old of used.slice(KEPT)) delete talks[old];
  used = used.slice(0, KEPT);
  set({ talks, chats: withChat(known.chats, chat) });
}

export { Problem };
