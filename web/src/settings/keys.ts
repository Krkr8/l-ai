/** Keys that bring the quick box, such as `Ctrl+Alt+Space`. The engine checks them again. */
import { language } from "../words";

const OTHERS = [
  "Space",
  "Home",
  "End",
  "Insert",
  "Period",
  "Comma",
  "Slash",
  "Semicolon",
  "Quote",
  "Minus",
  "Equal",
];

/** The keys that are held down now, or nothing while there isn't a whole shortcut yet. */
export function pressed(event: Pick<KeyboardEvent, "code" | "ctrlKey" | "altKey" | "shiftKey" | "metaKey">) {
  // `code` is the place of the key, so this works with any language on the keyboard.
  const found = /^(?:Key([A-Z])|Digit(\d)|(F\d{1,2}))$/.exec(event.code);
  const key = found?.slice(1).find(Boolean) ?? OTHERS.find((one) => one === event.code);
  if (!key || !(event.ctrlKey || event.altKey || event.metaKey)) return null;
  return [
    event.ctrlKey && "Ctrl",
    event.altKey && "Alt",
    event.shiftKey && "Shift",
    event.metaKey && "Super",
    key,
  ]
    .filter(Boolean)
    .join("+");
}

const SIGNS: Record<string, string> = {
  Period: ".",
  Comma: ",",
  Slash: "/",
  Semicolon: ";",
  Quote: "'",
  Minus: "-",
  Equal: "=",
};

/** What is printed on the keys of a German keyboard. */
const GERMAN: Record<string, string> = {
  Ctrl: "Strg",
  Shift: "Umschalt",
  Space: "Leertaste",
  Home: "Pos1",
  End: "Ende",
  Insert: "Einfg",
};

export const keyName = (key: string) => (language().startsWith("de") && GERMAN[key]) || SIGNS[key] || key;

export const shown = (keys: string) => keys.split("+").map(keyName).join(" + ");
