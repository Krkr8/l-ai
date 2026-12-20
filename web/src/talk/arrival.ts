/**
 * Lets a reply appear at a steady pace, however unevenly the model sends it.
 *
 * The pace follows the model: what comes in bursts is spread out, and what waits is never more than about half
 * a second of reading behind.
 */
import { useEffect, useReducer, useRef } from "react";
import { Units } from "../markdown/units";
import type { Message, Part } from "../state/types";

const BEHIND = 0.45; // seconds to catch up with what waits
const SLOWEST = 60; // letters per second
const AVERAGE = 1.2; // seconds over which the model's own pace is measured
const FAR = 4000; // letters that are too many to show one by one, after the page was asleep

export class Pen {
  private part = 0;
  private units = new Units();
  private known = 0; // letters that have arrived
  private shown = 0;
  private pace = 0;
  private owed = 0;
  private parts: Part[] = [];
  private writing = true;

  /** Starts after everything that is there already. */
  constructor(message: Message) {
    this.take(message);
    this.jump();
  }

  take(message: Message) {
    const here = this.parts[this.part];
    this.parts = message.parts;
    if (here && this.parts[this.part]?.id !== here.id) this.back();
    this.writing = message.state === "writing";
  }

  private jump() {
    this.part = Math.max(0, this.parts.length - 1);
    const text = this.parts[this.part]?.text ?? "";
    this.units = new Units(text, text.length);
    this.known = this.shown = this.length();
  }

  /** What was being shown has been taken back: goes on after what is left. */
  private back() {
    this.part = Math.min(this.part, this.parts.length);
    this.units = new Units();
    this.known = this.length();
    this.shown = this.length();
    for (const part of this.parts.slice(this.part)) if (part.kind === "text") this.shown -= part.text.length;
  }

  private length() {
    let sum = 0;
    for (const part of this.parts) if (part.kind === "text") sum += part.text.length;
    return sum;
  }

  /** Whether anything that has arrived can't be seen yet. */
  get behind() {
    return this.part < this.parts.length - 1 || this.rest();
  }

  get finished() {
    return !this.writing && this.part >= this.parts.length - 1 && !this.rest();
  }

  private rest() {
    const part = this.parts[this.part];
    return part?.kind === "text" && this.units.at < part.text.length;
  }

  /** Goes on for [seconds]. Says whether anything new can be seen. */
  move(seconds: number): boolean {
    const length = this.length();
    const arrived = length - this.known;
    this.known = length;
    if (length - this.shown > FAR && seconds > 0.5) {
      this.jump();
      return true;
    }
    const time = Math.max(seconds, 0.001);
    this.pace += (arrived / time - this.pace) * Math.min(1, time / AVERAGE);
    const behind = length - this.shown;
    const speed = Math.max(SLOWEST, this.pace + (behind - this.pace * 0.2) / BEHIND);
    this.owed = Math.min(this.owed + speed * Math.min(time, 0.1), Math.max(speed * 0.1, 12));

    let changed = false;
    while (this.owed > 0) {
      const part = this.parts[this.part];
      if (!part) break;
      const last = this.part === this.parts.length - 1;
      if (part.kind === "text") {
        const from = this.units.at;
        if (this.units.next(part.text, !last || !this.writing)) {
          this.owed -= this.units.at - from;
          this.shown += this.units.at - from;
          changed = true;
          continue;
        }
      }
      if (last) break;
      this.part++;
      this.units = new Units();
      changed = true;
    }
    if (this.owed > 0 && !this.rest()) this.owed = 0;
    return changed;
  }

  /** The parts as far as they can be seen. */
  visible(): Part[] {
    return this.parts
      .slice(0, this.part + 1)
      .map((part, index) =>
        index === this.part && part.kind === "text" && this.units.at < part.text.length
          ? { ...part, text: part.text.slice(0, this.units.at) }
          : part,
      );
  }
}

const calm = matchMedia("(prefers-reduced-motion: reduce)");

/** What can be seen of a message right now, and whether more is on its way. */
export function useArrival(message: Message): { parts: Part[]; arriving: boolean } {
  const [, redraw] = useReducer((count: number) => count + 1, 0);
  const pen = useRef<Pen>(undefined);
  const frame = useRef(0);
  const last = useRef(0);
  if (!pen.current && message.state === "writing") pen.current = new Pen(message);
  pen.current?.take(message);

  useEffect(() => {
    const here = pen.current;
    if (!here || frame.current || (message.state === "writing" && !message.parts.length)) return;
    const step = (now: number) => {
      const changed = here.move((now - last.current) / 1000);
      last.current = now;
      if (changed || here.finished) redraw();
      if (here.finished) {
        pen.current = undefined;
        frame.current = 0;
      } else frame.current = here.behind ? requestAnimationFrame(step) : 0;
    };
    last.current ||= performance.now();
    frame.current = requestAnimationFrame(step);
  }, [message]);
  useEffect(() => () => cancelAnimationFrame(frame.current), []);

  if (!pen.current) return { parts: message.parts, arriving: false };
  if (calm.matches) return { parts: message.parts, arriving: message.state === "writing" };
  return { parts: pen.current.visible(), arriving: true };
}
