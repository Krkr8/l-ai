/** What a person can do. */
import { ask } from "./api";
import { freshModel, freshThink } from "./page";
import { keep } from "./store";
import type {
  ActionState,
  Activity,
  Ahead,
  Brought,
  Chat,
  Computer,
  Connector,
  ConnectorTool,
  Deleted,
  Export,
  FileBrief,
  Found,
  Looked,
  MainFile,
  MainVersion,
  Model,
  Opened,
  Project,
  Schedule,
  Settings,
  Source,
  Used,
} from "./types";

/** [key] makes sure that the same message is never sent twice. */
export type Writing = { text: string; files: string[]; key: string; quotes?: Quote[] };
/** A passage of an earlier message in the same chat, and what the person says about it. */
export type Quote = { message: string; text: string; about: string };

/** A new chat begins with its first message, so there are never empty ones. */
export async function startChat(
  writing: Writing,
  project: string | null,
  model: string | null,
  temporary = false,
): Promise<string> {
  const think = freshThink.get();
  const opened = await ask<Opened>("POST", "/chats", {
    ...writing,
    project,
    think,
    ...(temporary ? { temporary } : {}),
    ...(model ? { model } : {}),
  });
  freshThink.set(null);
  if (model) freshModel.set(null);
  keep(opened);
  return opened.chat.id;
}

/** While a reply is being written, it waits, and goes when that is done. */
export const send = (chat: string, writing: Writing) =>
  ask("POST", `/chats/${chat}/messages`, { ...writing, ahead: true });
export const sendAhead = (chat: string) => ask("POST", `/chats/${chat}/ahead`);
export const takeBack = (chat: string) => ask<{ ahead: Ahead | null }>("DELETE", `/chats/${chat}/ahead`);
export const stop = (chat: string) => ask("POST", `/chats/${chat}/stop`);
/** [texts] are the person's own words: with quotes, one for each text that is there. */
export const edit = (message: string, texts: string[]) => ask("POST", `/messages/${message}/edit`, { texts });
export const retry = (message: string) => ask("POST", `/messages/${message}/retry`);
export const show = (message: string) => ask("POST", `/messages/${message}/show`);
export const changeChat = (
  chat: string,
  changes: Partial<Pick<Chat, "title" | "pinned" | "archived" | "model" | "think" | "project">>,
) => ask("PATCH", `/chats/${chat}`, changes);
export type ForSeveral = { archived: boolean } | { project: string | null } | { deleted: boolean };
export const changeChats = (chats: string[], how: ForSeveral) =>
  ask("POST", "/chats/several", { chats, ...how });
/** A temporary chat becomes a usual one. */
export const keepChat = (chat: string) => ask("PATCH", `/chats/${chat}`, { temporary: false });
export const deleteChat = (chat: string) => ask("DELETE", `/chats/${chat}`);
export const restoreChat = (chat: string) => ask("POST", `/chats/${chat}/restore`);
/** What helps to find a mistake, without anything about the person. */
export const report = () => ask<{ text: string }>("GET", "/report");
export const deleted = () => ask<{ days: number; deleted: Deleted[] }>("GET", "/deleted");
/** For good. Without an id, all of them. */
export const forgetDeleted = (id?: string) => ask("DELETE", id ? `/deleted/${id}` : "/deleted");
export const changeSettings = (changes: Partial<Settings>) => ask("PATCH", "/settings", changes);

/** Something that only the desktop app can do. */
export const desktop = (
  what:
    | { do: "quit" | "hide" | "look" | "install" | "seen" }
    | { do: "open"; to: string }
    | { do: "size"; height: number },
) => ask("POST", "/desktop", what);

/** Quits L-Ai. The window can do that too, when no engine answers. */
export const quit = () =>
  desktop({ do: "quit" }).catch((error) => {
    if (!("inDesktopApp" in window)) throw error;
    location.href = "http://l-ai.invalid/quit"; // never asked for: the window understands it
  });

// --- the main file

type Change = { base: string; before?: number | null };

/** The way in for the person's other devices. */
/** A code that lets one new device in. */
export const deviceCode = () => ask<{ code: string; minutes: number }>("POST", "/link", { do: "code" });
export const stopWaiting = () => ask("POST", "/link", { do: "stop" });
export const changeRelay = (relay: string) => ask("POST", "/link", { do: "relay", relay });
export const removeDevice = (id: string) => ask("DELETE", `/link/${id}`);
export const remote = (what: "look" | "sign_in" | "connect" | "on" | "off") =>
  ask("POST", "/remote", { do: what });
/** Makes this L-Ai a window to the one at an address, or one of its own again. */
export const lookInto = (to: string | null) => ask("POST", "/window", { to });
export type Reachable = { name: string; address: string };
export const otherComputers = () => ask<{ found: Reachable[] }>("POST", "/window/search");

export const readMain = () => ask<MainFile>("GET", "/main");
export const saveMain = (text: string, base: string, last = false) =>
  ask<Change>("PUT", "/main", { text, base }, { last });
export const addToMain = (text: string, heading: string | null) =>
  ask<Change>("POST", "/main/add", { text, heading });
export const mainVersions = () => ask<{ versions: MainVersion[] }>("GET", "/main/versions");
export const mainVersion = (id: number) => ask<{ text: string }>("GET", `/main/versions/${id}`);
export const restoreMain = (id: number, base: string) =>
  ask<Change>("POST", `/main/versions/${id}/restore`, { base });
export const decide = (message: string, part: number, add: boolean) =>
  ask<Change>("POST", `/messages/${message}/suggestions/${part}`, { add });

// --- projects, files and search

export const createProject = async (name: string) =>
  (await ask<{ project: Project }>("POST", "/projects", { name })).project;
export const changeProject = (project: string, changes: Partial<Omit<Project, "id" | "files">>) =>
  ask("PATCH", `/projects/${project}`, changes);
export const deleteProject = (project: string) => ask("DELETE", `/projects/${project}`);
export const restoreProject = (project: string) => ask("POST", `/projects/${project}/restore`);
export const addProjectFile = (project: string, file: string) =>
  ask("POST", `/projects/${project}/files`, { file });
export const removeProjectFile = (project: string, file: string) =>
  ask("DELETE", `/projects/${project}/files/${file}`);
export const addUpload = async (name: string, file: Blob) =>
  (await ask<{ file: FileBrief }>("POST", `/files?name=${encodeURIComponent(name)}`, file)).file;
export const makeBackup = () => ask<Saved & { size: number }>("POST", "/backup");
export const showSaved = (path: string) => ask("POST", "/backup/show", { path });
/** null: the next ones open without one again. */
export const protectBackups = (password: string | null) => ask("PUT", "/backup/password", { password });
export const lookAtBackup = (file: Blob) =>
  ask<Looked | { token: string; locked: true }>("POST", "/backup/look", file);
export const openBackup = (token: string, password: string) =>
  ask<Looked>("POST", "/backup/open", { token, password });
/** `protected` says whether new backups open only with the password of this one. null: it had none. */
type Restored = { added: Looked["counts"]; main: boolean; protected: boolean | null };
export const restoreBackup = (token: string, main: "take" | "keep" | null) =>
  ask<Restored>("POST", "/backup/restore", { token, main });
export const seenDamage = () => ask("POST", "/damaged/seen");
export const forgetBackup = (token: string) => ask("POST", "/backup/forget", { token });
/** In the app the file is saved where downloads go. Elsewhere the browser keeps it, from the address. */
export const saveChat = (chat: string) => ask<Saved>("POST", `/chats/${chat}/markdown`);
export const saveAllChats = () => ask<Saved & { chats: number }>("POST", "/export");
/** Chats from another assistant: what is in the file, and then adding them. */
export const lookAtExport = (file: Blob) => ask<Export>("POST", "/import/look", file);
export const addExport = (token: string) => ask<Brought>("POST", "/import", { token });
export const stopAdding = () => ask("POST", "/import/stop");
export const chatFile = (chat: string) => `/api/chats/${chat}/markdown`;
export type Saved = { path: string; name: string };
export const search = (text: string) => ask<Found>("GET", `/search?q=${encodeURIComponent(text)}`);
/** Shows the version of the conversation that a message is in, and says which chat that is. */
export const reveal = (message: string) => ask<{ chat: string }>("POST", `/messages/${message}/reveal`);

// --- models

type Added = { source: Source; available: Model[] };
type Wanted = { kind: string; key?: string; address?: string; name?: string };

export const computer = () => ask<Computer>("GET", "/computer");
export const askSoon = (model: string) => ask("POST", "/soon", { model });
export const used = () => ask<Used>("GET", "/usage");
export const connect = (wanted: Wanted) => ask<Added>("POST", "/sources", wanted);
export const available = (source: string) => ask<{ models: Model[] }>("GET", `/sources/${source}/models`);
export const changeSource = (source: string, changes: { name?: string; key?: string; models?: string[] }) =>
  ask("PATCH", `/sources/${source}`, changes);
export const removeSource = (source: string) => ask("DELETE", `/sources/${source}`);

export type Entry = { name: string; path: string; size?: number };
export type Folder = {
  path: string;
  parent: string | null;
  folders: Entry[];
  files: Entry[];
  drives: Entry[];
};

export const modelFiles = () => ask<{ files: Entry[] }>("GET", "/model-files");
export const folder = (path?: string) =>
  ask<Folder>("GET", `/folders${path === undefined ? "" : `?path=${encodeURIComponent(path)}`}`);
export const addFile = (path: string) => ask<{ model: string }>("POST", "/model-files", { path });
export const removeFile = (id: string, deleteIt: boolean) =>
  ask("DELETE", `/model-files/${encodeURIComponent(id)}${deleteIt ? "?file=delete" : ""}`);

export const fetchModel = (id: string) => ask("POST", `/downloads/${id}`);
export const pauseDownload = (id: string) => ask("POST", `/downloads/${id}/pause`);
export const dropDownload = (id: string) => ask("DELETE", `/downloads/${id}`);
export const pauseAI = (on: boolean) => ask("POST", "/pause", { on });

// --- connectors

export type FullConnector = Connector & { tools: ConnectorTool[] };
type Wish = { address: string; name: string; client_id?: string; secret?: string; token?: string };
type ToolChoice = Pick<ConnectorTool, "print" | "changes" | "on">;

const one = async (asked: Promise<{ connector: FullConnector }>) => (await asked).connector;
export const addConnector = (wish: Wish) => one(ask("POST", "/connectors", wish));
export const connector = (id: string) => one(ask("GET", `/connectors/${id}`));
export const changeConnector = (
  id: string,
  changes: Partial<Pick<Connector, "name" | "on" | "local_only" | "only_asked" | "folder">> & {
    token?: string;
    link?: string | null;
  },
) => ask("PATCH", `/connectors/${id}`, changes);
export const fetchSpeech = () => ask("POST", "/speech/fetch", {});
export const removeSpeech = () => ask("DELETE", "/speech");
export const fetchVoice = () => ask("POST", "/voice/fetch", {});
export const removeVoice = () => ask("DELETE", "/voice");
export const wordsOf = async (recording: Blob) =>
  (await ask<{ text: string }>("POST", "/speech", recording)).text;

/** Downloads what one of L-Ai's own tools needs. */
export const fetchFor = (id: string) => ask("POST", `/connectors/${id}/fetch`, {});
export const addPrompt = (name: string, text: string) => ask("POST", "/prompts", { name, text });
export const changePrompt = (id: string, name: string, text: string) =>
  ask("PUT", `/prompts/${id}`, { name, text });
export const removePrompt = (id: string) => ask("DELETE", `/prompts/${id}`);
export const readReminder = (id: number, later: boolean) => ask("POST", `/reminders/${id}`, { later });
export const removeReminder = (id: number) => ask("DELETE", `/reminders/${id}`);
export const removeConnector = (id: string) => ask("DELETE", `/connectors/${id}`);
export const lookAtConnector = (id: string) => one(ask("POST", `/connectors/${id}/look`, {}));
/** Only what the person saw is agreed to, so every tool comes with its print. */
export const agreeToTools = (id: string, tools: Record<string, ToolChoice>, local_only?: boolean) =>
  one(ask("PUT", `/connectors/${id}/tools`, { tools, ...(local_only === undefined ? {} : { local_only }) }));
export const signIn = (id: string, client?: { client_id: string; secret?: string }) =>
  ask<{ address: string }>("POST", `/connectors/${id}/sign-in`, client ?? {});
export const signOut = (id: string) => ask("POST", `/connectors/${id}/sign-out`);
export const answerAction = (action: string, yes: boolean) =>
  ask<{ state: ActionState }>("POST", `/actions/${action}`, { yes });
export const activity = (before?: number) =>
  ask<{ activity: Activity[]; more: boolean }>(
    "GET",
    `/activity${before === undefined ? "" : `?before=${before}`}`,
  );

// --- messages that come by themselves

export type ScheduleWish = Partial<Omit<Schedule, "id" | "next">>;
export type Preview = {
  tool: string | null;
  values: Record<string, unknown> | null;
  tools: { name: string; title: string; inputs: Inputs; values: Record<string, unknown> }[];
};
export type Inputs = { properties?: Record<string, { type?: unknown; description?: string }> };
export const addSchedule = (wish: ScheduleWish) => ask<{ id: string }>("POST", "/scheduled", wish);
export const changeSchedule = (id: string, wish: ScheduleWish) => ask("PATCH", `/scheduled/${id}`, wish);
export const removeSchedule = (id: string) => ask("DELETE", `/scheduled/${id}`);
export const sendNow = (id: string) => ask<{ chat: string }>("POST", `/scheduled/${id}/send`, {});
export const previewLookup = (connector: string, ahead: number) =>
  ask<Preview>("POST", "/scheduled/preview", { connector, ahead });
