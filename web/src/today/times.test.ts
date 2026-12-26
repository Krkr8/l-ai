import { describe, expect, it } from "vitest";
import { speak } from "../words";
import { clock, dayFrom, daysInWords, nextTime, readTime } from "./times";

describe("days and times of scheduled messages", () => {
  it("says days like a person would", () => {
    expect(daysInWords([0, 1, 2, 3, 4, 5, 6])).toBe("Every day");
    expect(daysInWords([4, 0, 2, 1, 3])).toBe("Monday to Friday");
    expect(daysInWords([6])).toBe("Sunday");
    expect(daysInWords([0, 2])).toBe("Monday and Wednesday");
    expect(daysInWords([6, 0, 2])).toBe("Sun, Mon, and Wed");
  });
  it("reads a time however it is written", () => {
    const same = { "07:30": "07:30", "7:30": "07:30", " 7.30 ": "07:30", "0730": "07:30", "7h30": "07:30" };
    const half = {
      "7 am": "07:00",
      "12 am": "00:00",
      "12:15pm": "12:15",
      "7:30 PM": "19:30",
      "19": "19:00",
      "0205p": "14:05",
      "9a": "09:00",
      "9 a.m.": "09:00",
    };
    for (const [text, time] of Object.entries({ ...same, ...half })) expect(readTime(text)).toBe(time);
    for (const text of ["", "24:00", "7:60", "13 pm", "0 am", "noon", "7:30:15", "-7"])
      expect(readTime(text)).toBeUndefined();
  });
  it("writes a time like the language does", () => {
    expect(clock("19:05")).toMatch(/^7:05\sPM$/);
  });
  it("reads what it wrote itself, in every language", async () => {
    for (const one of ["en", "de", "ar"] as const) {
      await speak(one);
      for (const time of ["00:00", "07:30", "12:15", "19:05"]) expect(readTime(clock(time))).toBe(time);
    }
    await speak("en");
  });
  it("says a day as it is seen from another one", () => {
    const seen = (day: string) => dayFrom(day, "2026-03-28");
    expect(seen("2026-03-27")).toBe("yesterday");
    expect(seen("2026-03-28")).toBe("today");
    expect(seen("2026-03-29")).toBe("tomorrow"); // clocks change that night in many places
    expect(seen("2026-04-03")).toBe("Friday");
    expect(seen("2026-04-04")).toBe("Apr 4"); // Saturday would mean today
    expect(seen("2026-03-25")).toBe("Mar 25");
    expect(seen("2025-12-31")).toBe("Dec 31, 2025");
  });
  it("says when the next one comes", () => {
    expect(nextTime("2026-03-29T07:30", new Date(2026, 2, 28, 23, 59))).toMatch(/^tomorrow, 7:30\sAM$/);
  });
});
