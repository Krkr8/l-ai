/** Answering to one passage: mark it, click on "Reply", and it stands above what is written next. */
import { Reply, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { seeking } from "../state/page";
import { get } from "../state/store";
import type { Part } from "../state/types";
import { t } from "../words";
import { keepQuote, useQuote } from "./drafts";

const MOST = 4000; // letters. More than that is a whole message, which is above anyway
const ROOM = 44; // pixels that the button needs above or below the marked words
const HANDLES = 26; // pixels below them, for what a phone puts there to change the selection
const touch = matchMedia("(hover: none) and (pointer: coarse)");

type Passage = { message: string; text: string; x: number; y: number };

const around = (node: Node) =>
  (node instanceof Element ? node : node.parentElement)?.closest("[data-message]");

/** The marked words, when all of them stand in one message, and where the button belongs. */
function marked(scroller: HTMLElement, column: HTMLElement): Passage | null {
  const selection = getSelection();
  if (!selection?.rangeCount || selection.isCollapsed) return null;
  const range = selection.getRangeAt(0);
  const article = around(range.startContainer) ?? around(range.endContainer);
  const words = article?.querySelector(".bubble, .writing");
  if (!(article instanceof HTMLElement) || !words || !column.contains(article)) return null;
  // Three clicks mark a paragraph up to the beginning of whatever comes next, which can be another message.
  const inside = range.cloneRange();
  const whole = new Range();
  whole.selectNodeContents(words);
  if (inside.compareBoundaryPoints(Range.START_TO_START, whole) < 0)
    inside.setStart(whole.startContainer, whole.startOffset);
  if (inside.compareBoundaryPoints(Range.END_TO_END, whole) > 0)
    inside.setEnd(whole.endContainer, whole.endOffset);
  if (inside.toString().trim() !== range.toString().trim()) return null;
  const text = selection.toString().trim();
  const lines = [...inside.getClientRects()].filter((one) => one.width > 1 && one.height > 1);
  const [first, last] = [lines[0], lines.at(-1)];
  if (!text || !first || !last) return null;

  const box = scroller.getBoundingClientRect();
  const from = column.getBoundingClientRect();
  const above = !touch.matches && first.top - ROOM >= box.top;
  const below = last.bottom + (touch.matches ? HANDLES : 0);
  // A long passage can begin and end out of sight. Then the button stands in the upper part of what is seen.
  const y = above ? first.top - ROOM + 4 : below + ROOM <= box.bottom ? below + 6 : box.top + 12;
  const line = above ? first : last;
  return {
    message: article.dataset.message ?? "",
    text: text.length > MOST ? `${text.slice(0, MOST).trimEnd()}…` : text,
    x: Math.round(Math.max(56, Math.min(line.left + line.width / 2 - from.left, from.width - 56))),
    y: Math.round(y - from.top),
  };
}

type Places = {
  chat: string;
  scroller: React.RefObject<HTMLElement | null>;
  column: React.RefObject<HTMLElement | null>;
};

/** The button beside marked words. It lies in the conversation, so it moves along when that is scrolled. */
export function ReplyTo({ chat, scroller, column }: Places) {
  const [passage, setPassage] = useState<Passage | null>(null);
  const look = useCallback(() => {
    const found = scroller.current && column.current && marked(scroller.current, column.current);
    setPassage((before) =>
      found && before && (Object.keys(found) as (keyof Passage)[]).every((key) => found[key] === before[key])
        ? before
        : found || null,
    );
  }, [scroller, column]);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let held = false; // the mouse is still marking
    const soon = (after: number) => {
      clearTimeout(timer);
      timer = setTimeout(look, after);
    };
    const changed = () => {
      clearTimeout(timer);
      if (held || getSelection()?.isCollapsed) setPassage(null);
      else soon(touch.matches ? 250 : 60);
    };
    const down = (event: PointerEvent) => {
      held = event.pointerType === "mouse" && event.button === 0;
    };
    const up = () => {
      held = false;
      soon(10); // a click takes the selection away only after this
    };
    document.addEventListener("selectionchange", changed);
    document.addEventListener("pointerdown", down, true);
    document.addEventListener("pointerup", up, true);
    document.addEventListener("pointercancel", up, true);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("selectionchange", changed);
      document.removeEventListener("pointerdown", down, true);
      document.removeEventListener("pointerup", up, true);
      document.removeEventListener("pointercancel", up, true);
    };
  }, [look]);
  const shown = passage !== null;
  useEffect(() => {
    if (!shown || !column.current) return;
    const watcher = new ResizeObserver(look); // the text above it grew, or the window got another size
    watcher.observe(column.current);
    const pressed = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault(); // it would stop the reply that is being written
      getSelection()?.removeAllRanges();
    };
    addEventListener("keydown", pressed, true);
    return () => {
      watcher.disconnect();
      removeEventListener("keydown", pressed, true);
    };
  }, [shown, look, column]);
  if (!passage) return null;
  return (
    <button
      type="button"
      className="reply-to"
      style={{ left: passage.x, top: passage.y }}
      onMouseDown={(event) => event.preventDefault()} // the words stay marked until it is done
      onClick={() => {
        keepQuote(chat, { message: passage.message, text: passage.text });
        getSelection()?.removeAllRanges();
        setPassage(null);
        dispatchEvent(new Event("reply-now"));
      }}
    >
      <Reply size={16} className="turns" />
      {t("quote.reply")}
    </button>
  );
}

/** What the next message answers to, above the place where it is written. */
export function Quoting({ place }: { place: string }) {
  const quote = useQuote(place);
  if (!quote) return null;
  return (
    <div className="quoting">
      <Reply size={16} className="turns" />
      <span className="hidden">{t("quote.label")}</span>
      <p dir="auto">{quote.text}</p>
      <button
        type="button"
        className="icon"
        onClick={() => {
          keepQuote(place, null);
          dispatchEvent(new Event("reply-now"));
        }}
        aria-label={t("quote.remove")}
        data-tip={t("quote.remove")}
      >
        <X size={15} />
      </button>
    </div>
  );
}

/** The passage above a message that was sent. A click leads to where it is from. */
export function Quoted({ chat, part }: { chat: string; part: Part }) {
  const show = () => {
    const message = part.data?.message ?? "";
    if (!get().talks[chat]?.messages.some((one) => one.id === message)) return;
    const lines = part.text.split("\n").map((line) => line.trim());
    const marks = lines.length > 1 ? lines.filter((line) => line.length > 11) : lines;
    seeking.set({ chat, message, marks });
  };
  return (
    <button type="button" className="quoted" onClick={show} data-tip={t("quote.show")}>
      <span className="hidden">{t("quote.label")}</span>
      <span dir="auto">{part.text}</span>
    </button>
  );
}
