import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { describe, expect, it } from "vitest";
import type { Part } from "../state/types";
import { Action } from "./Action";

function card(input: object, more: object = {}, answer = ""): HTMLElement {
  const data = { action: "a", connector: "c", where: "Mail", tool: "send_mail", title: "Send mail" };
  const part = {
    id: 1,
    kind: "action",
    text: answer,
    data: { ...data, changes: true, state: "asking", input, ...more },
  } as unknown as Part;
  const box = document.createElement("div");
  flushSync(() => createRoot(box).render(<Action part={part} />));
  return box;
}

const marked = (box: HTMLElement) => [...box.querySelectorAll("mark")].map((one) => one.textContent);
const words = (...found: string[]) => ({ changes: false, why: { what: "words", words: found } });

describe("a card shows exactly what is sent", () => {
  it("marks the words that didn't come from the person", () => {
    expect(marked(card({ query: "Müller Café roses" }, words("Müller", "Café")))).toEqual(["Müller", "Café"]);
    expect(marked(card({ query: "1987-04-12" }, words("1987-04-12")))).toEqual(["Sunday, April 12, 1987"]);
    expect(marked(card({ most: 4711, tags: ["safe"] }, words("4711", "safe")))).toEqual(["4711", "safe"]);
    expect(marked(card({ hunter: true }, words("hunter")))).toEqual(["Hunter"]);
  });
  it("shows hidden letters everywhere", () => {
    const box = card({ "to\u202e": "x\u200b" }, { title: "Refresh\u202e tsil\u200b" });
    expect(box.innerHTML).not.toMatch(/[\u202e\u200b]/);
    expect(box.textContent).toContain("U+202E");
  });
  it("never shows a list like one text", () => {
    const list = card({ to: ["a@example.org", "b@example.org"] });
    expect([...list.querySelectorAll("li")].map((one) => one.textContent)).toEqual([
      "a@example.org",
      "b@example.org",
    ]);
    expect(card({ to: "a@example.org, b@example.org" }).querySelector("li")).toBeNull();
  });
  it("says that signs could hold something", () => {
    expect(card({ query: "!? !!" }, { changes: false, why: { what: "signs" } }).textContent).toContain(
      "This holds signs",
    );
  });
  it("shows at once what came back with an error", () => {
    const box = card({}, { state: "unsure", problem: "said_error" }, "It may have been sent.");
    expect(box.querySelector(".answer")?.textContent).toBe("It may have been sent.");
    expect(box.textContent).toContain("Check in Mail before trying again");
  });
});
