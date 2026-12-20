/** Where the page is. It stays in the address, so that "back" and reloading work. */
import { shared } from "./little";

export type Route = { at: "chat"; chat: string | null } | { at: "settings"; part?: string };

function read(): Route {
  const [, first, second] = location.hash.split("/");
  if (first === "settings") return second ? { at: "settings", part: second } : { at: "settings" };
  if (first === "chat" && second) return { at: "chat", chat: second };
  return { at: "chat", chat: null };
}

export const route = shared<Route>(read());
addEventListener("hashchange", () => route.set(read()));

function address(to: Route) {
  if (to.at === "settings") return to.part ? `#/settings/${to.part}` : "#/settings";
  return to.chat ? `#/chat/${to.chat}` : "#/";
}

export function go(to: Route, replace = false) {
  if (address(to) === (location.hash || "#/")) return;
  if (replace) history.replaceState(null, "", address(to));
  else history.pushState(null, "", address(to));
  route.set(to);
}
addEventListener("popstate", () => route.set(read()));
