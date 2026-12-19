/** What a person can do. */
import { ask, randomKey } from "./api";
import { keep } from "./store";
import type { Chat, Opened, Settings } from "./types";

/** A new chat begins with its first message, so there are never empty ones. */
export async function startChat(text: string, key: string): Promise<string> {
  const opened = await ask<Opened>("POST", "/chats", { text, key });
  keep(opened);
  return opened.chat.id;
}

export const send = (chat: string, text: string, key = randomKey()) =>
  ask("POST", `/chats/${chat}/messages`, { text, key });
export const stop = (chat: string) => ask("POST", `/chats/${chat}/stop`);
export const edit = (message: string, text: string) => ask("POST", `/messages/${message}/edit`, { text });
export const retry = (message: string) => ask("POST", `/messages/${message}/retry`);
export const show = (message: string) => ask("POST", `/messages/${message}/show`);
export const changeChat = (chat: string, changes: Partial<Pick<Chat, "title" | "pinned">>) =>
  ask("PATCH", `/chats/${chat}`, changes);
export const deleteChat = (chat: string) => ask("DELETE", `/chats/${chat}`);
export const restoreChat = (chat: string) => ask("POST", `/chats/${chat}/restore`);
export const changeSettings = (changes: Partial<Settings>) => ask("PATCH", "/settings", changes);
