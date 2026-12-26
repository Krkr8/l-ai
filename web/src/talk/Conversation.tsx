import { ArrowDown } from "lucide-react";
import {
  useCallback,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { quiet } from "../state/aloud";
import { seeking } from "../state/page";
import { load, useKnown } from "../state/store";
import type { Message } from "../state/types";
import { t } from "../words";
import { left, open, useFollow } from "./follow";
import { type Goal, opened, showFound } from "./found";
import { MessageView } from "./Message";
import { ReplyTo } from "./Quote";

const MORE = 12; // messages added when the edge comes near
const MOST = 70; // messages that are there at the same time
const EDGE = 1600; // pixels

/** A rough guess is enough to fill the window and a bit more. */
const height = (message: Message) => {
  let sum = 70;
  for (const part of message.parts) {
    if (part.kind !== "text") continue;
    sum += (part.text.length / 80 + part.text.split("\n").length) * 22;
  }
  return message.role === "person" ? Math.min(sum, 400) : sum;
};

function reach(messages: Message[], from: number, pixels: number): number {
  let at = from;
  for (let sum = 0; at > 0 && sum < pixels; at--) sum += height(messages[at - 1] as Message);
  return at;
}

export type Handle = { toEnd: () => void };

export function Conversation({ chat, handle }: { chat: string; handle: React.Ref<Handle> }) {
  const messages = useKnown((known) => known.talks[chat]?.messages);
  const [trouble, setTrouble] = useState(false);
  useEffect(() => {
    if (!messages) load(chat).catch(() => setTrouble(true));
  }, [chat, messages]);
  if (!messages)
    return <div className="conversation empty">{trouble && <p className="aside">{t("chat.gone")}</p>}</div>;
  return <Shown chat={chat} messages={messages} handle={handle} />;
}

function Shown({ chat, messages, handle }: { chat: string; messages: Message[]; handle: React.Ref<Handle> }) {
  const scroller = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const [first] = useState(() => {
    const place = left.get(chat);
    const index = place ? messages.findIndex((message) => message.id === place.message) : -1;
    return index >= 0 && place ? { index, place } : undefined;
  });
  // `to` counts from the end, so new messages are always part of it.
  const [range, setRange] = useState(() =>
    first
      ? {
          from: reach(messages, first.index, innerHeight),
          beyond: Math.max(0, messages.length - first.index - 20),
        }
      : { from: reach(messages, messages.length, innerHeight * 1.6), beyond: 0 },
  );
  const { away, toEnd, leave, following } = useFollow(scroller, content);
  const from = Math.min(range.from, Math.max(0, messages.length - 1));
  const to = messages.length - range.beyond;
  const shown = messages.slice(from, to);
  const free = !messages.some((message) => message.state === "writing");

  // When messages are added or taken away above, what the person looks at stays where it is.
  const goal = useRef<Goal>(undefined);
  const anchor = useRef<{ message: string; top: number }>(undefined);
  const look = useCallback(() => {
    const box = scroller.current;
    if (!box) return undefined;
    const top = box.getBoundingClientRect().top;
    for (const one of box.querySelectorAll<HTMLElement>("[data-message]")) {
      const place = one.getBoundingClientRect();
      if (place.bottom > top + 1) return { message: one.dataset.message ?? "", top: place.top - top };
    }
    return undefined;
  }, []);
  const hold = useCallback((place: { message: string; top: number } | undefined) => {
    const box = scroller.current;
    const one = place && box?.querySelector(`[data-message="${place.message}"]`);
    if (!box || !one) return;
    box.scrollTop += one.getBoundingClientRect().top - box.getBoundingClientRect().top - place.top;
  }, []);

  // biome-ignore lint/correctness/useExhaustiveDependencies: only when the range has changed
  useLayoutEffect(() => {
    hold(anchor.current);
    anchor.current = undefined;
    const found = goal.current;
    goal.current = undefined;
    if (found) requestAnimationFrame(() => scroller.current && showFound(scroller.current, found));
  }, [range]);

  // biome-ignore lint/correctness/useExhaustiveDependencies: only once, when the chat is opened
  useLayoutEffect(() => {
    if (first) {
      leave();
      hold(first.place);
    } else toEnd(true);
    return () => {
      const place = following.current ? undefined : look();
      if (place) left.set(chat, place);
      else left.delete(chat);
    };
  }, []);

  // A search leads to one message, which may be far away or in another version of the conversation.
  const wanted = seeking.use();
  const place = wanted?.chat === chat ? messages.findIndex((one) => one.id === wanted.message) : -1;
  // biome-ignore lint/correctness/useExhaustiveDependencies: only when there is something to go to
  useLayoutEffect(() => {
    if (!wanted || place < 0) return;
    seeking.set(null);
    opened.set(wanted.message);
    leave();
    anchor.current = { message: wanted.message, top: 64 };
    goal.current = wanted;
    setRange({
      from: reach(messages, place, innerHeight),
      beyond: Math.max(0, messages.length - place - 20),
    });
  }, [wanted, place]);

  const total = messages.length;
  const change = useCallback(
    (next: (range: { from: number; beyond: number }) => { from: number; beyond: number }) => {
      anchor.current ??= look();
      setRange(next);
    },
    [look],
  );
  const above = useEdge(scroller, () =>
    change(({ from, beyond }) => {
      const start = Math.max(0, from - MORE);
      return { from: start, beyond: following.current ? beyond : Math.max(beyond, total - start - MOST) };
    }),
  );
  const below = useEdge(scroller, () =>
    change(({ from, beyond }) => {
      const rest = Math.max(0, beyond - MORE);
      return { from: Math.max(from, total - rest - MOST), beyond: rest };
    }),
  );

  const down = useCallback(() => {
    if (range.beyond) setRange({ from: reach(messages, messages.length, innerHeight * 1.6), beyond: 0 });
    toEnd(range.beyond > 0);
  }, [range.beyond, messages, toEnd]);
  useImperativeHandle(handle, () => ({ toEnd: down }), [down]);
  useEffect(() => {
    open.set(chat, down);
    return () => {
      open.delete(chat);
    };
  }, [chat, down]);
  // biome-ignore lint/correctness/useExhaustiveDependencies: a chat that isn't open any more isn't read on
  useEffect(() => quiet, [chat]);
  // The end was only drawn after `toEnd` when messages had been left out.
  useLayoutEffect(() => {
    if (range.beyond === 0 && following.current) toEnd(true);
  }, [range.beyond, following, toEnd]);

  // Who wrote an answer is only worth a line when it could have been somebody else.
  const several = useMemo(
    () =>
      new Set(messages.filter((one) => one.role === "assistant" && one.model).map((one) => one.model)).size >
      1,
    [messages],
  );

  return (
    <>
      <section
        className="conversation"
        ref={scroller}
        // biome-ignore lint/a11y/noNoninteractiveTabindex: it has to be scrollable from the keyboard
        tabIndex={0}
        aria-label={t("chat.label")}
        // Whoever clicked into it knows where they are, and needs no frame around it after the next key.
        onPointerDown={(event) => event.currentTarget.setAttribute("data-pointed", "")}
        onBlur={(event) =>
          event.target === event.currentTarget && event.target.removeAttribute("data-pointed")
        }
      >
        <div className="column" ref={content}>
          {from > 0 && <div key={`above ${from}`} className="edge" ref={above} />}
          {shown.map((message) => (
            <MessageView key={message.id} message={message} free={free} signed={several} />
          ))}
          {range.beyond > 0 && <div key={`below ${range.beyond}`} className="edge" ref={below} />}
          <ReplyTo chat={chat} scroller={scroller} column={content} />
        </div>
      </section>
      <button
        type="button"
        className="down icon"
        data-on={away || range.beyond > 0 || undefined}
        tabIndex={away ? 0 : -1}
        onClick={down}
        aria-label={t("chat.down")}
        data-tip={t("chat.down")}
      >
        <ArrowDown size={18} />
      </button>
    </>
  );
}

/** Calls [near] when the edge is close to being seen. The edge is a new element after every change, so it goes on. */
function useEdge(scroller: React.RefObject<HTMLElement | null>, near: () => void) {
  const latest = useRef(near);
  latest.current = near;
  return useCallback(
    (edge: HTMLElement | null) => {
      const root = edge?.closest(".conversation") ?? scroller.current;
      if (!edge || !root) return;
      const watcher = new IntersectionObserver(([entry]) => entry?.isIntersecting && latest.current(), {
        root,
        rootMargin: `${EDGE}px 0px`,
      });
      watcher.observe(edge);
      return () => watcher.disconnect();
    },
    [scroller],
  );
}
