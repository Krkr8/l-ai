/** What a person can do. */
import { ask, randomKey } from "./api";
import { freshThink } from "./page";
import { keep } from "./store";
import type { Chat, Computer, Model, Opened, Settings, Source } from "./types";

/** A new chat begins with its first message, so there are never empty ones. */
export async function startChat(text: string, key: string): Promise<string> {
  const opened = await ask<Opened>("POST", "/chats", { text, key, think: freshThink.get() });
  freshThink.set(null);
  keep(opened);
  return opened.chat.id;
}

export const send = (chat: string, text: string, key = randomKey()) =>
  ask("POST", `/chats/${chat}/messages`, { text, key });
export const stop = (chat: string) => ask("POST", `/chats/${chat}/stop`);
export const edit = (message: string, text: string) => ask("POST", `/messages/${message}/edit`, { text });
export const retry = (message: string) => ask("POST", `/messages/${message}/retry`);
export const show = (message: string) => ask("POST", `/messages/${message}/show`);
export const changeChat = (
  chat: string,
  changes: Partial<Pick<Chat, "title" | "pinned" | "model" | "think">>,
) => ask("PATCH", `/chats/${chat}`, changes);
export const deleteChat = (chat: string) => ask("DELETE", `/chats/${chat}`);
export const restoreChat = (chat: string) => ask("POST", `/chats/${chat}/restore`);
export const changeSettings = (changes: Partial<Settings>) => ask("PATCH", "/settings", changes);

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
