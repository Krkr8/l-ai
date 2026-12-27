import { expect, test } from "vitest";
import { speak } from "../words";
import { pressed, shown } from "./keys";

const press = (code: string, ...held: ("ctrl" | "alt" | "shift" | "meta")[]) =>
  pressed({
    code,
    ctrlKey: held.includes("ctrl"),
    altKey: held.includes("alt"),
    shiftKey: held.includes("shift"),
    metaKey: held.includes("meta"),
  });

test("keys become a shortcut as soon as it is whole", () => {
  expect(press("ControlLeft", "ctrl")).toBeNull();
  expect(press("Space", "ctrl", "alt")).toBe("Ctrl+Alt+Space");
  expect(press("KeyL", "shift", "alt")).toBe("Alt+Shift+L");
  expect(press("Digit5", "meta")).toBe("Super+5");
  expect(press("F9", "ctrl")).toBe("Ctrl+F9");
});

test("keys that are needed for typing stay free", () => {
  expect(press("KeyL")).toBeNull();
  expect(press("KeyL", "shift")).toBeNull();
  expect(press("Enter", "ctrl")).toBeNull();
});

test("signs are shown as signs", () => {
  expect(shown("Ctrl+Shift+Period")).toBe("Ctrl + Shift + .");
});

test("keys are named as they are on a German keyboard", async () => {
  await speak("de");
  expect(shown("Ctrl+Alt+Space")).toBe("Strg + Alt + Leertaste");
  expect(shown("Alt+Shift+Period")).toBe("Alt + Umschalt + .");
  await speak("en");
});
