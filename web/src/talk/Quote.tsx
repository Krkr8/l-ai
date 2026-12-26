/** Answering to passages: mark one, click on "Reply", say something about it or not, and mark the next. All of them
 * go along with the next message. */
import { Check, Reply, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Grow } from "../pieces/Grow";
import { randomKey } from "../state/api";
import { say, seeking } from "../state/page";
import { get } from "../state/store";
import type { Part } from "../state/types";
import { t } from "../words";
import { keepQuotes, type Marked, quotesOf, sayAbout, useQuotes } from "./drafts";

const MOST = 4000; // letters. More than that is a whole message, which is above anyway
const MANY = 20; // passages in one message
const WIDTH = 320; // pixels of the field for a comment
const SHOWN = "quoting";
const ROOM = 44; // pixels that the button needs above or below the marked words
const HANDLES = 26; // pixels below them, for what a phone puts there to change the selection
const touch = matchMedia("(hover: none) and (pointer: coarse)");

type Passage = { message: string; text: string; x: number; y: number; above: boolean; range: Range };

const around = (node: Node) =>
  (node instanceof Element ? node : node.parentElement)?.closest("[data-message]");

/** The marked words, when all of them stand in one message, and where the button belongs. */
function marked(scroller: HTMLElement, column: HTMLElement): Passage | null {
  const selection = getSelection();
  if (!selection?.rangeCount || selection.isCollapsed) return null;
  const range = selection.getRangeAt(0);
  const article = around(range.startContainer) ?? around(range.endContainer);
  // A message with several passages has several texts.
  const words = [...(article?.querySelectorAll(".bubble, .writing") ?? [])].find(
    (one) => one.contains(range.startContainer) || one.contains(range.endContainer),
  );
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
    above,
    range: inside,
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
  const [asked, setAsked] = useState<(Passage & { key: string }) | null>(null);
  const look = useCallback(() => {
    const found = scroller.current && column.current && marked(scroller.current, column.current);
    setPassage((before) =>
      found && before && (["message", "text", "x", "y"] as const).every((key) => found[key] === before[key])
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
  const done = useCallback(() => setAsked(null), []);
  if (asked) return <Beside key={asked.key} chat={chat} passage={asked} column={column} close={done} />;
  if (!passage) return null;
  return (
    <button
      type="button"
      className="reply-to"
      style={{ left: passage.x, top: passage.y }}
      onMouseDown={(event) => event.preventDefault()} // the words stay marked until it is done
      onClick={() => {
        const { message, text } = passage;
        const before = quotesOf(chat);
        if (before.length >= MANY) return say(t("quote.most", { count: MANY }));
        const key = randomKey();
        keepQuotes(chat, [...before, { key, message, text, about: "" }]);
        setAsked({ ...passage, key });
        getSelection()?.removeAllRanges();
        setPassage(null);
      }}
    >
      <Reply size={16} className="turns" />
      {t("quote.reply")}
    </button>
  );
}

const toBox = () => dispatchEvent(new Event("reply-now"));

/** The field for a comment, where the words stand. The passage is in the message already, so closing loses nothing. */
function Beside({
  chat,
  passage,
  column,
  close,
}: {
  chat: string;
  passage: Passage & { key: string };
  column: Places["column"];
  close: () => void;
}) {
  const one = useQuotes(chat).find((one) => one.key === passage.key);
  const card = useRef<HTMLDivElement>(null);
  const { range } = passage;
  useEffect(() => {
    if (!("highlights" in CSS)) return;
    CSS.highlights.set(SHOWN, new Highlight(range));
    return () => void CSS.highlights.delete(SHOWN);
  }, [range]);
  useEffect(() => {
    card.current?.scrollIntoView({ block: "nearest" });
    const down = (event: PointerEvent) => {
      if (!card.current?.contains(event.target as Node)) close();
    };
    document.addEventListener("pointerdown", down, true);
    return () => document.removeEventListener("pointerdown", down, true);
  }, [close]);
  const gone = !one; // it was sent or taken away
  useEffect(() => {
    if (gone) close();
  }, [gone, close]);
  if (!one) return null;
  const room = (column.current?.clientWidth ?? WIDTH) / 2;
  const half = Math.min(WIDTH / 2, room);
  const x = Math.max(half, Math.min(passage.x, room * 2 - half));
  // Above the words it grows upwards, and never covers them.
  const y = passage.above ? passage.y + ROOM - 8 : passage.y;
  return (
    <div
      ref={card}
      className="about-quote"
      data-above={passage.above || undefined}
      style={{ left: x, top: y, width: half * 2 }}
    >
      <About
        place={chat}
        one={one}
        close={() => {
          close();
          toBox();
        }}
      />
    </div>
  );
}

/** What the person says about one passage. Kept with every letter. */
const About = ({ place, one, close }: { place: string; one: Marked; close: () => void }) => (
  <div className="remark">
    <Grow
      value={one.about}
      onChange={(about) => sayAbout(place, one.key, about)}
      label={t("quote.about")}
      hint={t("quote.hint")}
      autoFocus
      onEnter={close}
      onEscape={close}
    />
    <button
      type="button"
      className="round"
      onClick={close}
      aria-label={t("quote.done")}
      data-tip={t("quote.done")}
    >
      <Check size={17} strokeWidth={2.25} />
    </button>
  </div>
);

/** What the next message answers to, above the place where it is written. */
export function Quoting({ place }: { place: string }) {
  const quotes = useQuotes(place);
  const [changing, setChanging] = useState("");
  if (!quotes.length) return null;
  return (
    <ul className="quoting" aria-label={t("quote.all")}>
      {quotes.map((one) => (
        <li key={one.key} data-changing={changing === one.key || undefined}>
          <button
            type="button"
            className="what"
            onClick={() => setChanging(changing === one.key ? "" : one.key)}
            aria-expanded={changing === one.key}
            data-tip={changing === one.key ? undefined : t("quote.change")}
          >
            <Reply size={15} className="turns" />
            <span className="two">
              {one.about.trim() && changing !== one.key && <span dir="auto">{one.about}</span>}
              <q dir="auto">{one.text}</q>
            </span>
          </button>
          <button
            type="button"
            className="icon"
            onClick={() => {
              keepQuotes(
                place,
                quotesOf(place).filter((other) => other.key !== one.key),
              );
              toBox();
            }}
            aria-label={t("quote.remove")}
            data-tip={t("quote.remove")}
          >
            <X size={15} />
          </button>
          {changing === one.key && (
            <About
              place={place}
              one={one}
              close={() => {
                setChanging("");
                toBox();
              }}
            />
          )}
        </li>
      ))}
    </ul>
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
