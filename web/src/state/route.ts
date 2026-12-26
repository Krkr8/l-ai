/** Where the page is. It stays in the address, so that "back" and reloading work. */
import { shared } from "./little";

export type Route =
  | { at: "chat"; chat: string | null; temporary?: true }
  | { at: "project"; project: string }
  | { at: "main" }
  | { at: "today" }
  | { at: "activity" }
  | { at: "deleted" }
  | { at: "chats" }
  | { at: "connector"; connector: string }
  | { at: "settings"; part?: string };

function read(): Route {
  const [, first, second] = location.hash.split("/");
  if (first === "settings") return second ? { at: "settings", part: second } : { at: "settings" };
  if (first === "activity") return { at: "activity" };
  if (first === "deleted") return { at: "deleted" };
  if (first === "chats") return { at: "chats" };
  if (first === "connector" && second) return { at: "connector", connector: second };
  if (first === "today") return { at: "today" };
  if (first === "main") return { at: "main" };
  if (first === "project" && second) return { at: "project", project: second };
  if (first === "chat" && second) return { at: "chat", chat: second };
  if (first === "temporary") return { at: "chat", chat: null, temporary: true };
  return { at: "chat", chat: null };
}

export const route = shared<Route>(read());
addEventListener("hashchange", () => route.set(read()));

function address(to: Route) {
  if (to.at === "settings") return to.part ? `#/settings/${to.part}` : "#/settings";
  if (to.at === "today") return "#/today";
  if (to.at === "main") return "#/main";
  if (to.at === "activity" || to.at === "deleted" || to.at === "chats") return `#/${to.at}`;
  if (to.at === "connector") return `#/connector/${to.connector}`;
  if (to.at === "project") return `#/project/${to.project}`;
  if (to.chat) return `#/chat/${to.chat}`;
  return to.temporary ? "#/temporary" : "#/";
}

export function go(to: Route, replace = false) {
  if (address(to) === (location.hash || "#/")) return;
  if (replace) history.replaceState(null, "", address(to));
  else history.pushState(null, "", address(to));
  route.set(to);
}
addEventListener("popstate", () => route.set(read()));
