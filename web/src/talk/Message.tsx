import { ChevronLeft, ChevronRight, CircleAlert, NotebookPen, Pencil, RotateCw } from "lucide-react";
import { Fragment, memo, type ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Action } from "../connectors/Action";
import { Markdown } from "../markdown/Markdown";
import { Suggestion } from "../notes/Suggestion";
import { CopyButton } from "../pieces/Copy";
import { Grow } from "../pieces/Grow";
import * as actions from "../state/actions";
import { attempt, noting } from "../state/page";
import { go } from "../state/route";
import { get, useKnown } from "../state/store";
import type { FileBrief, Message, Part, ScheduledData } from "../state/types";
import { Facts, Heading, Trouble, WayOut, why } from "../today/Facts";
import { problem, t, type Word, when } from "../words";
import { Aloud } from "./Aloud";
import { useArrival } from "./arrival";
import { Details } from "./Details";
import { Sent } from "./Files";
import { showEnd } from "./follow";
import { opened } from "./found";
import { Quoted } from "./Quote";
import { Steps } from "./Steps";
import { whyWaiting } from "./waiting";

const textOf = (parts: Part[]) =>
  parts
    .filter((part) => part.kind === "text")
    .map((part) => part.text)
    .join("\n\n");

/** "\$30" is only for the page: a model writes it so that a price isn't taken for a formula. Code stays as it is. */
const withoutSlashes = (text: string) =>
  text.replace(/(```[\s\S]*?(?:```|$)|`[^`\n]*`)|\\([$~])/g, (_, code, sign) => code ?? sign);

type Shown = { message: Message; free: boolean; signed: boolean };

/** [free] says that no reply is being written in this chat, so it can be changed. [signed] tells which model wrote it. */
export const MessageView = memo(function MessageView({ message, free, signed }: Shown) {
  return message.role === "person" ? (
    <Said message={message} free={free} />
  ) : (
    <Reply message={message} free={free} signed={signed} />
  );
});

// --- what the person wrote

const LONG = 900; // letters
const MANY = 12; // lines

function Said({ message, free }: { message: Message; free: boolean }) {
  const [editing, setEditing] = useState(false);
  const text = textOf(message.parts);
  if (editing) return <Editor message={message} close={() => setEditing(false)} />;
  return (
    <article className="said" data-message={message.id} aria-label={t("message.you")}>
      <Written message={message}>
        {(part) => <Bubble key={part.id} text={part.text} message={message.id} />}
      </Written>
      <div className="actions">
        <Versions message={message} free={free} />
        <div className="extra">
          {text && <CopyButton text={withQuotes(message.parts)} label={t("message.copy")} />}
          {text && <Keep text={text} />}
          {free && text && (
            <IconButton label={t("message.edit")} onClick={() => setEditing(true)}>
              <Pencil size={16} />
            </IconButton>
          )}
        </div>
      </div>
    </article>
  );
}

/** The passages, the files and the texts in the order in which they were written. */
function Written({ message, children }: { message: Message; children: (part: Part) => ReactNode }) {
  const files = message.parts.filter((part) => part.kind === "file");
  return message.parts.map((part) =>
    part.kind === "quote" ? (
      <Quoted key={part.id} chat={message.chat} part={part} />
    ) : part.kind === "text" ? (
      children(part)
    ) : (
      part === files[0] && <Sent key={part.id} files={files.map((one) => one.data as FileBrief)} />
    ),
  );
}

const withQuotes = (parts: Part[]) =>
  parts
    .filter((part) => part.kind === "quote" || part.kind === "text")
    .map((part) => (part.kind === "quote" ? part.text.replace(/^/gm, "> ") : part.text))
    .join("\n\n");

function Bubble({ text, message }: { text: string; message: string }) {
  const [whole, setWhole] = useState(false);
  const found = opened.use() === message;
  useEffect(() => {
    if (found) setWhole(true);
  }, [found]);
  const lines = text.split("\n");
  const long = text.length > LONG || lines.length > MANY;
  return (
    <>
      <div className="bubble" data-folded={(long && !whole) || undefined}>
        {lines.map((line, index) => (
          <p key={index} dir="auto">
            {line || "\u200b"}
          </p>
        ))}
      </div>
      {long && (
        <button type="button" className="quiet" onClick={() => setWhole(!whole)} aria-expanded={whole}>
          {t(whole ? "message.less" : "message.more")}
        </button>
      )}
    </>
  );
}

/** The files and the passages stay with the message, so they stay in sight. */
function Editor({ message, close }: { message: Message; close: () => void }) {
  const texts = message.parts.filter((part) => part.kind === "text");
  const [values, setValues] = useState(() => texts.map((part) => part.text));
  const ready = values.some((one) => one.trim());
  const save = async () => {
    if (
      ready &&
      (await attempt(
        actions.edit(
          message.id,
          values.map((one) => one.trim()),
        ),
      ))
    )
      close();
  };
  return (
    <article className="said editing" data-message={message.id}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <Written message={message}>
          {(part) => {
            const at = texts.indexOf(part);
            return (
              <div className="own" key={part.id}>
                <Grow
                  value={values[at] ?? ""}
                  onChange={(value) => setValues(values.map((one, index) => (index === at ? value : one)))}
                  label={t("message.edit_label")}
                  autoFocus={at === texts.length - 1}
                  onEnter={save}
                  onEscape={close}
                />
              </div>
            );
          }}
        </Written>
        <div className="buttons">
          <button type="button" className="button" onClick={close}>
            {t("message.cancel")}
          </button>
          <button type="submit" className="button main" disabled={!ready}>
            {t("box.send")}
          </button>
        </div>
      </form>
    </article>
  );
}

// --- what the assistant wrote

function Reply({ message, free, signed }: Shown) {
  const { parts, arriving } = useArrival(message);
  const own = parts[0]?.kind === "scheduled" ? (parts[0].data as unknown as ScheduledData) : undefined;
  const paused = useKnown((known) => known.local.paused);
  const source = useSource(message);
  const model = source?.models.find((one) => message.model === `${source.id}/${one.name}`)?.label;
  // What was looked up for a message that came by itself is worth knowing, but not the first thing to read.
  const lookups = (part: Part) => (part.kind === "action" ? 1 : part.kind === "step" ? 2 : 0);
  const groups = together(own ? [...parts].sort((one, other) => lookups(one) - lookups(other)) : parts);
  const found = message.parts.find((part) => part.kind === "facts");
  const end = parts.at(-1)?.id; // what is being written now. Lookups may stand below it
  const text = arriving ? "" : [textOf(message.parts), found?.text].filter(Boolean).join("\n\n");
  return (
    <article
      className="reply"
      data-message={message.id}
      aria-busy={arriving}
      data-arriving={arriving || undefined}
      data-checking={
        parts.some((part) => part.data?.what === "checking" && part.data.state === "busy") || undefined
      }
    >
      <Pen on={arriving} told={<Waiting message={message} />}>
        {groups.map((group, index) => {
          const last = index === groups.length - 1;
          const first = group[0] as Part;
          if (first.kind === "text")
            return (
              <Markdown
                key={first.id}
                text={first.text}
                arriving={arriving && first.id === end}
                cut={message.state !== "done"}
              />
            );
          if (own && first.kind === "scheduled")
            return (
              <Fragment key={first.id}>
                <Heading data={own} created={message.created} />
                {found && <Trouble part={found} />}
              </Fragment>
            );
          if (own && first.kind === "facts")
            return (
              <Facts
                key={first.id}
                part={first}
                about={own}
                paused={paused}
                told={message.parts.some((one) => one.kind === "text" && one.text.trim())}
              />
            );
          if (first.kind === "suggestion")
            return <Suggestion key={first.id} message={message.id} part={first} />;
          if (first.kind === "action") return <Action key={first.id} part={first} />;
          if (first.kind === "file") return <Sent key={first.id} files={[first.data as FileBrief]} />;
          if (first.kind === "note") return <Note key={first.id} data={first.data ?? {}} />;
          return (
            <Steps key={first.id} parts={group} busy={arriving && (last || first.data?.state === "busy")} />
          );
        })}
      </Pen>
      {!arriving && <Ending message={message} free={free} />}
      <div className="actions">
        <Versions message={message} free={free} />
        <div className="extra">
          {text && <CopyButton text={withoutSlashes(text)} label={t("message.copy")} />}
          {text && <Aloud message={message.id} text={text} />}
          {text && <Keep text={text} />}
          {free && !["failed", "waiting"].includes(message.state) && <Retry message={message} />}
          <Details message={message} model={model} />
        </div>
        {signed && model && <bdi className="signature one">{model}</bdi>}
      </div>
    </article>
  );
}

/** What the app itself has to say about a reply, and what the person can do about it. */
function Note({ data }: { data: Record<string, unknown> }) {
  const {
    what,
    name = "",
    percent = "",
    since,
    problem: code,
    connector,
    count = 0,
  } = data as Record<string, string>;
  return (
    <p className="aside">
      {t(`note.${what}` as Word, { name, percent, count, time: since ? when(Number(since), true) : "" })}
      {code && ` ${why(code, name.split(", ")[0] ?? "")}`}
      {connector && <WayOut id={connector} />}
    </p>
  );
}

/** Steps and thoughts that follow each other belong together. */
function together(parts: Part[]): Part[][] {
  const groups: Part[][] = [];
  const step = (part?: Part) => part?.kind === "step" || part?.kind === "thought";
  for (const part of parts) {
    const last = groups.at(-1);
    if (last && step(part) && step(last[0])) last.push(part);
    else groups.push([part]);
  }
  return groups;
}

/**
 * The sign that a reply is being written: the foot of the L, going down along with the text.
 * It is moved with a transform, so that it never pushes anything.
 */
function Pen({ on, told, children }: { on: boolean; told: ReactNode; children: ReactNode }) {
  const inside = useRef<HTMLDivElement>(null);
  const pen = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const box = inside.current;
    if (!on || !box) return;
    const watcher = new ResizeObserver(([entry]) => {
      pen.current?.style.setProperty("transform", `translateY(${entry?.contentRect.height ?? 0}px)`);
    });
    watcher.observe(box);
    return () => watcher.disconnect();
  }, [on]);
  return (
    <div className="writing">
      <div ref={inside}>{children}</div>
      {on && (
        <i ref={pen} className="pen">
          <b />
          {told}
        </i>
      )}
    </div>
  );
}

const PATIENCE = 3000; // ms without anything new
const VERY_PATIENT = 12_000; // ms after which somebody asks whether the other side is there at all

/** Why nothing comes. It stands beside the pen, so that it never moves anything. */
function Waiting({ message }: { message: Message }) {
  const last = message.parts.at(-1);
  const now = `${message.parts.length} ${last?.text.length} ${last?.data?.state}`;
  // Who comes back to a chat that has been waiting for a while doesn't wait once more to hear why.
  const [slow, setSlow] = useState(() =>
    last?.kind !== "text" && Date.now() - message.created * 1000 > PATIENCE ? now : "",
  );
  const [long, setLong] = useState("");
  useEffect(() => {
    const timers = [setTimeout(() => setSlow(now), PATIENCE), setTimeout(() => setLong(now), VERY_PATIENT)];
    return () => timers.forEach(clearTimeout);
  }, [now]);
  const answering = useKnown((known) => known.local.answering);
  const starting = useKnown((known) => known.local.state === "starting");
  const picture = useKnown((known) =>
    known.talks[message.chat]?.messages
      .find((one) => one.id === message.parent)
      ?.parts.some((part) => part.kind === "file" && part.data?.kind === "image"),
  );
  const source = useSource(message);
  const model = source?.models.find((one) => message.model === `${source.id}/${one.name}`);
  if (slow !== now) return null;
  const why = whyWaiting(message, {
    long: long === now,
    answering,
    starting,
    away: !!model?.away,
    picture: !!picture && !!model?.sees,
  });
  if (!why) return null;
  return <span>{t(why, { name: source?.name ?? "" })}</span>;
}

function useSource(message: Message) {
  return useKnown((known) => known.sources.find((one) => message.model?.startsWith(`${one.id}/`)));
}

function Ending({ message, free }: { message: Message; free: boolean }) {
  const source = useSource(message);
  if (message.state === "stopped") return <p className="aside">{t("message.stopped")}</p>;
  if (message.state === "interrupted") return <p className="aside">{t("message.interrupted")}</p>;
  if (message.state !== "failed" || !message.problem) return null;
  const { kind, wait, detail } = message.problem;
  return (
    <div className="trouble" role="alert">
      <CircleAlert size={18} />
      <div>
        <p>
          {kind === "paused" && !message.parts.length
            ? t("problem.paused_before")
            : kind === "too_fast" && wait
              ? t("problem.too_fast_wait", { seconds: Math.ceil(wait) })
              : kind === "unreachable" && source?.models.every((one) => one.away)
                ? t("add.no_internet", { name: source.name })
                : problem(kind)}
        </p>
        {detail && kind !== "unreachable" && kind !== "silent" && (
          <p className="detail">{t("problem.detail", { detail })}</p>
        )}
        <div className="buttons">
          {free && <Again message={message} />}
          <Way message={message} />
        </div>
      </div>
    </div>
  );
}

function Again({ message }: { message: Message }) {
  const paused = useKnown((known) => known.local.paused) && message.problem?.kind === "paused";
  const again = async () => {
    if (paused) await actions.pauseAI(false);
    await retry(message);
    return true;
  };
  return (
    <button type="button" className="button" onClick={() => attempt(again())}>
      {t(paused ? "pause.resume_retry" : "message.retry")}
    </button>
  );
}

/** Where the person can do something about it. */
function Way({ message }: { message: Message }) {
  const kind = message.problem?.kind ?? "";
  const source = useSource(message);
  const place = useKnown((known) => known.places.find((one) => one.kind === source?.kind));
  if (kind === "no_credit" && place?.billing)
    return (
      <a className="button" href={place.billing} target="_blank" rel="noreferrer">
        {t("add.add_credit", { name: place.name })}
      </a>
    );
  if (["wrong_key", "no_key", "no_file", "no_model", "model_gone"].includes(kind))
    return (
      <button type="button" className="button" onClick={() => go({ at: "settings", part: "models" })}>
        {t("model.manage")}
      </button>
    );
  return null;
}

// --- for both

/** Puts this message, or what is selected in it, into the main file. */
function Keep({ text }: { text: string }) {
  const chosen = useRef("");
  const look = (button: HTMLElement) => {
    const selection = getSelection();
    const article = button.closest("article");
    chosen.current =
      selection && article?.contains(selection.anchorNode) && article.contains(selection.focusNode)
        ? selection.toString().trim()
        : "";
  };
  return (
    <button
      type="button"
      className="icon"
      aria-label={t("note.add")}
      data-tip={t("note.add")}
      // Some browsers have forgotten the selection by the time of the click.
      onPointerDown={(event) => look(event.currentTarget)}
      onClick={(event) => {
        if (event.detail === 0) look(event.currentTarget);
        noting.set(chosen.current || text);
      }}
    >
      <NotebookPen size={16} />
    </button>
  );
}

/** Whoever tries the last message again wants to see what comes, also after scrolling up a little. */
const retry = async (message: Message) => {
  const last = get().talks[message.chat]?.messages.at(-1)?.id === message.id;
  await actions.retry(message.id);
  if (last) showEnd(message.chat);
};

const Retry = ({ message }: { message: Message }) => (
  <IconButton label={t("message.retry")} onClick={() => attempt(retry(message))}>
    <RotateCw size={16} />
  </IconButton>
);

function Versions({ message, free }: { message: Message; free: boolean }) {
  const { versions, id } = message;
  if (versions.length < 2) return null;
  const at = versions.indexOf(id);
  const to = (index: number) => () => attempt(actions.show(versions[index] as string));
  return (
    <div className="versions">
      <IconButton label={t("message.earlier")} onClick={to(at - 1)} disabled={!free || at === 0}>
        <ChevronLeft size={16} className="turns" />
      </IconButton>
      <span role="img" aria-label={t("message.version", { number: at + 1, count: versions.length })}>
        {at + 1}/{versions.length}
      </span>
      <IconButton
        label={t("message.later")}
        onClick={to(at + 1)}
        disabled={!free || at === versions.length - 1}
      >
        <ChevronRight size={16} className="turns" />
      </IconButton>
    </div>
  );
}

type IconButtonProps = {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  /** For a button that switches something on and off. */
  pressed?: boolean;
  children: ReactNode;
};

export const IconButton = ({ label, onClick, disabled, pressed, children }: IconButtonProps) => (
  <button
    type="button"
    className="icon"
    aria-label={label}
    data-tip={label}
    onClick={onClick}
    disabled={disabled}
    aria-pressed={pressed}
  >
    {children}
  </button>
);

/** Tells people who listen instead of looking when a reply begins and ends. */
export function Announce({ writing, name }: { writing: boolean; name: string }) {
  const [text, setText] = useState("");
  const was = useRef(writing);
  useEffect(() => {
    if (was.current !== writing) setText(t(writing ? "message.writing" : "message.finished", { name }));
    was.current = writing;
  }, [writing, name]);
  return (
    <div className="hidden" role="status">
      {text}
    </div>
  );
}
