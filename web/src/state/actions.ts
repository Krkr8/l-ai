/** What a person can do. */
import { ask } from "./api";
import { freshThink } from "./page";
import { keep } from "./store";
import type {
  Chat,
  Computer,
  FileBrief,
  Found,
  MainFile,
  MainVersion,
  Model,
  Opened,
  Project,
  Settings,
  Source,
} from "./types";

/** [key] makes sure that the same message is never sent twice. */
export type Writing = { text: string; files: string[]; key: string };

/** A new chat begins with its first message, so there are never empty ones. */
export async function startChat(writing: Writing, project: string | null): Promise<string> {
  const opened = await ask<Opened>("POST", "/chats", { ...writing, project, think: freshThink.get() });
  freshThink.set(null);
  keep(opened);
  return opened.chat.id;
}

export const send = (chat: string, writing: Writing) => ask("POST", `/chats/${chat}/messages`, writing);
export const stop = (chat: string) => ask("POST", `/chats/${chat}/stop`);
export const edit = (message: string, text: string) => ask("POST", `/messages/${message}/edit`, { text });
export const retry = (message: string) => ask("POST", `/messages/${message}/retry`);
export const show = (message: string) => ask("POST", `/messages/${message}/show`);
export const changeChat = (
  chat: string,
  changes: Partial<Pick<Chat, "title" | "pinned" | "model" | "think" | "project">>,
) => ask("PATCH", `/chats/${chat}`, changes);
export const deleteChat = (chat: string) => ask("DELETE", `/chats/${chat}`);
export const restoreChat = (chat: string) => ask("POST", `/chats/${chat}/restore`);
export const changeSettings = (changes: Partial<Settings>) => ask("PATCH", "/settings", changes);

// --- the main file

type Change = { base: string; before?: number | null };

export const readMain = () => ask<MainFile>("GET", "/main");
export const saveMain = (text: string, base: string, last = false) =>
  ask<Change>("PUT", "/main", { text, base }, last);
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
export const changeProject = (project: string, changes: Partial<Omit<Project, "id">>) =>
  ask("PATCH", `/projects/${project}`, changes);
export const deleteProject = (project: string) => ask("DELETE", `/projects/${project}`);
export const restoreProject = (project: string) => ask("POST", `/projects/${project}/restore`);
export const addUpload = async (name: string, file: Blob) =>
  (await ask<{ file: FileBrief }>("POST", `/files?name=${encodeURIComponent(name)}`, file)).file;
export const search = (text: string) => ask<Found>("GET", `/search?q=${encodeURIComponent(text)}`);
/** Shows the version of the conversation that a message is in, and says which chat that is. */
export const reveal = (message: string) => ask<{ chat: string }>("POST", `/messages/${message}/reveal`);

// --- models

type Added = { source: Source; available: Model[] };
type Wanted = { kind: string; key?: string; address?: string; name?: string };

export const computer = () => ask<Computer>("GET", "/computer");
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
