import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { describe, expect, it } from "vitest";
import type { FactsData, Part, ScheduledData } from "../state/types";
import { Facts, Heading, Trouble } from "./Facts";

const shown = (what: React.ReactNode) => {
  const box = document.createElement("div");
  flushSync(() => createRoot(box).render(what));
  return box;
};
const about = { scheduled: "s", name: "Morning", slot: null, day: "2026-03-18" } as ScheduledData;
const facts = (data: Partial<FactsData>, paused = false) => {
  const all = { groups: [], texts: [], trouble: [], why: "", ahead: 0, looked: true, ...data };
  const part = { id: 1, kind: "facts", text: "", data: all } as unknown as Part;
  return shown(<Facts part={part} about={about} paused={paused} />);
};
const stuck = (trouble: FactsData["trouble"]) =>
  shown(<Trouble part={{ id: 1, kind: "facts", text: "", data: { trouble } } as unknown as Part} />);
const entry = (title: string, more = {}) => ({ title, from: "Tasks", day: "2026-03-18", time: "", ...more });

describe("a message that came by itself", () => {
  it("says when it was late", () => {
    const data = {
      scheduled: "s",
      name: "Morning",
      slot: "2026-03-18T07:30",
      day: "2026-03-18",
    } as ScheduledData;
    const at = (...when: [number, number, number, number, number]) => new Date(...when).getTime() / 1000;
    const text = (day: string, created: number) =>
      shown(<Heading data={{ ...data, day }} created={created} />)
        .querySelector("p")
        ?.textContent?.replace(/\u202f/g, " ");
    expect(text("2026-03-18", at(2026, 2, 18, 7, 31))).toBe("Wednesday, March 18, 7:30 AM");
    expect(text("2026-03-18", at(2026, 2, 18, 9, 5))).toBe(
      "Wednesday, March 18, 7:30 AM. It arrived late, at 9:05 AM.",
    );
    expect(text("2026-03-19", at(2026, 2, 19, 1, 0))).toBe(
      "Wednesday, March 18, 7:30 AM. It arrived late, on Thursday, March 19 at 1:00 AM.",
    );
  });
  it("shows what was found, and what is left out", () => {
    const box = facts({
      groups: [
        { what: "overdue", count: 14, entries: [entry("Taxes\u202e", { day: "2026-03-17" })] },
        { what: "today", count: 1, entries: [entry("Roses", { time: "15:00", from: "Calendar" })] },
      ],
    });
    const lines = [...box.querySelectorAll("li")].map((one) => one.textContent?.replace(/\u202f/g, " "));
    expect(lines).toEqual(["yesterdayTaxes⟨U+202E⟩ Tasks", "and 13 more", "3:00 PMRoses Calendar"]);
  });
  it("says why there are no words, and that nothing is due", () => {
    expect(facts({ why: "paused" }, true).textContent).toBe(
      "AI is paused, so this is only the list.Nothing is due.",
    );
    expect(facts({ why: "paused" }).textContent).toContain("AI was paused");
    expect(facts({ why: "partly", ahead: 13 }).textContent).toContain("what is due up to Tuesday, March 31.");
    expect(facts({ looked: false }).textContent).toBe("");
    const trouble = [{ from: "Tasks", problem: "unreachable" }];
    expect(stuck(trouble).textContent).toContain("Tasks can't be reached");
    expect(stuck([{ from: "Tasks", problem: "switched_off" }]).textContent).toBe(
      "Tasks is switched off, so nothing was looked up there.",
    );
    expect(stuck([{ from: "Tasks", problem: "unseen", connector: "x" }]).textContent).toContain(
      "Look at the tools of Tasks first.",
    );
    expect(facts({ why: "live", looked: false }).textContent).toContain("the weather or the news");
    expect(facts({ trouble }).textContent).not.toContain("Nothing is due");
  });
});
