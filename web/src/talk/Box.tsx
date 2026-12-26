import { ArrowUp, Paperclip, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Above, Below } from "../models/Around";
import { Picker } from "../models/Picker";
import { Grow } from "../pieces/Grow";
import { useChoosing } from "../prompts/choosing";
import * as actions from "../state/actions";
import { randomKey } from "../state/api";
import { attach, at as attachedAt, copiedPictures, MOST, put, settled, useAttached } from "../state/attached";
import { useChosen } from "../state/models";
import { attempt, finding, freshModel, say } from "../state/page";
import { get, Problem, useKnown } from "../state/store";
import { problem, t } from "../words";
import {
  added,
  addToDraft,
  draftOf,
  keepDraft,
  keepQuotes,
  moveDraft,
  quotesOf,
  TEMPORARY,
  useQuotes,
} from "./drafts";
import { Blind, Chips } from "./Files";
import { NextMessage } from "./NextMessage";
import { Quoting } from "./Quote";
import { Speak } from "./Speak";

const keyboard = matchMedia("(hover: hover) and (pointer: fine)");

export function Box({
  chat,
  project = null,
  temporary = false,
  writing,
  plain,
  sent,
}: {
  chat: string | null;
  /** Where a new chat will belong. */
  project?: string | null;
  /** Whether a new chat won't be kept. */
  temporary?: boolean;
  writing: boolean;
  /** Without the choice of a model, where there is no room for it. */
  plain?: boolean;
  sent: (chat: string) => void;
}) {
  const place = chat ?? (project ? `project ${project}` : plain ? "quick" : temporary ? TEMPORARY : "");
  const [text, setText] = useState(() => draftOf(place));
  const [trouble, setTrouble] = useState("");
  const [sending, setSending] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);
  const name = useKnown((known) => known.settings.name);
  const { choice } = useChosen(chat, project);
  const files = useAttached(place);
  const commented = useQuotes(place).some((one) => one.about.trim());
  const picking = useRef<HTMLInputElement>(null);
  // The same text gets the same key again, so trying twice never sends twice.
  const key = useRef({ text: "", key: "" });

  const at = useRef(place);
  useEffect(() => {
    at.current = place;
  }, [place]);
  const [shownFor, setShownFor] = useState(place);
  if (shownFor !== place) {
    setShownFor(place);
    setText(draftOf(place));
    setTrouble("");
    setSpeaking(false);
  }
  const more = added.use();
  useEffect(() => {
    if (more.place === place) setText(draftOf(place));
  }, [more, place]);
  useEffect(() => {
    if (keyboard.matches && place !== undefined) goOn(area.current);
  }, [place]);
  // "New chat" on the start page.
  useEffect(() => {
    const now = () => keyboard.matches && goOn(area.current);
    const answer = () => goOn(area.current); // somebody asked to write, so a phone may show its keyboard
    addEventListener("write-now", now);
    addEventListener("reply-now", answer);
    return () => {
      removeEventListener("write-now", now);
      removeEventListener("reply-now", answer);
    };
  }, []);

  // Typing anywhere means writing a message.
  useEffect(() => {
    const typed = (event: KeyboardEvent) => {
      const plain = event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey;
      const at = document.activeElement;
      const quiet = at === document.body || (at?.closest(".conversation") && !at.matches("input, textarea"));
      if (plain && event.key !== " " && quiet && !finding.get()) goOn(area.current);
    };
    addEventListener("keydown", typed);
    return () => removeEventListener("keydown", typed);
  }, []);

  const change = (value: string) => {
    keepDraft(place, value);
    setText(value);
    setTrouble("");
  };
  const choosing = useChoosing(
    text,
    (chosen) => {
      flushSync(() => change(chosen));
      area.current?.focus({ preventScroll: true });
      area.current?.setSelectionRange(chosen.length, chosen.length);
    },
    plain ?? false,
  );
  /** What was said goes where the cursor is, or behind what is written in the chat that it was meant for. */
  const heard = (said: string) => {
    const field = at.current === place ? area.current : null;
    const written = draftOf(place);
    const from = field?.selectionStart ?? written.length;
    const before = written.slice(0, from);
    const after = written.slice(field?.selectionEnd ?? from);
    const start = `${before}${before && !/\s$/.test(before) ? " " : ""}${said}`;
    const whole = `${start}${after && !/^\s/.test(after) ? " " : ""}${after}`;
    if (!field) return addToDraft(place, whole);
    flushSync(() => change(whole));
    field.setSelectionRange(start.length, start.length);
    if (keyboard.matches) field.focus({ preventScroll: true });
  };
  const add = (more: File[]) => {
    if (attachedAt(place).length + more.length > MOST) say(t("attach.most", { count: MOST }));
    attach(place, more);
  };
  const broken = files.some((one) => one.problem);
  const hadBroken = useRef(broken);
  useEffect(() => {
    if (hadBroken.current && !broken) setTrouble(""); // it was about a file that is gone now
    hadBroken.current = broken;
  }, [broken]);
  const dropping = useDrop(add);
  const ready = Boolean(text.trim()) || commented || files.some((one) => !one.problem);
  const send = async () => {
    const message = text.trim();
    if (!ready || sending) return;
    setSending(true);
    await settled(place);
    const along = attachedAt(place);
    if (at.current !== place || along.some((one) => one.problem)) {
      if (at.current === place) setTrouble(t("attach.broken"));
      return setSending(false);
    }
    const ids = along.flatMap((one) => (one.file ? [one.file.id] : []));
    const marked = chat ? quotesOf(place) : [];
    const quotes = marked.map(({ message, text, about }) => ({ message, text, about: about.trim() }));
    const same = JSON.stringify([message, ids, quotes]);
    if (key.current.text !== same) key.current = { text: same, key: randomKey() };
    const writes = { text: message, files: ids, key: key.current.key, ...(quotes.length ? { quotes } : {}) };
    put(place, []);
    keepQuotes(place, []);
    change(""); // at once: what is written from now on belongs to the next message
    try {
      const to =
        chat ??
        (await actions.startChat(writes, project, project || plain ? null : freshModel.get(), temporary));
      if (chat) await actions.send(chat, writes);
      key.current = { text: "", key: "" };
      if (!chat) moveDraft(place, to); // what was written and attached since then
      sent(to);
      // Sending it means having read what is said above.
      if (choice?.model.away && !get().settings.cloud_known)
        void attempt(actions.changeSettings({ cloud_known: true }));
    } catch (error) {
      put(place, [...along, ...attachedAt(place)]);
      if (marked.length) keepQuotes(place, [...marked, ...quotesOf(place)]);
      const since = draftOf(place);
      if (message) keepDraft(place, since ? `${message}\n${since}` : message);
      if (at.current === place) {
        setText(draftOf(place));
        setTrouble(problem(error instanceof Problem ? error.code : "unknown"));
      }
    }
    setSending(false);
  };
  return (
    <form
      className="box"
      data-dropping={dropping || undefined}
      onPaste={(event) => {
        const { files, types } = event.clipboardData;
        const places = event.clipboardData.getData("text/uri-list");
        // WebKit names that kind of text for copied files, but keeps their places to itself.
        const hidden = types.includes("text/uri-list") && !places;
        if (hidden || areFiles(event.clipboardData.getData("text/plain") || places, files.length)) {
          event.preventDefault();
          if (files.length) add([...files]);
          else say(t("attach.not_pasted"));
          return;
        }
        // An older WebKit on Linux says nothing about pictures here, but hands them over when asked.
        if (!types.length) return void copiedPictures().then((found) => found.length && add(found));
        if (!files.length || types.includes("text/plain")) return; // a copied table comes as a picture too
        event.preventDefault();
        add([...files]);
      }}
      onSubmit={(event) => {
        event.preventDefault();
        void send();
      }}
    >
      {chat && <NextMessage chat={chat} />}
      <Above chat={chat} project={project} />
      <Blind place={place} chat={chat} project={project} />
      {trouble && (
        <p className="refused" role="alert">
          {trouble}
        </p>
      )}
      {/* biome-ignore lint/a11y/noStaticElementInteractions lint/a11y/useKeyWithClickEvents: a larger target for the field inside */}
      <div
        className="field"
        onClick={(event) => {
          if (event.target instanceof HTMLElement && !event.target.closest("button"))
            area.current?.focus({ preventScroll: true });
        }}
      >
        <Quoting place={place} />
        <Chips place={place} />
        <Grow
          ref={area}
          value={text}
          onChange={change}
          label={t("box.label")}
          hint={t("box.hint", { name })}
          onEnter={send}
          onKey={choosing.key}
          list={choosing.active ? { id: "prompts-found", active: choosing.active } : undefined}
        />
        {choosing.shown}
        <div className="row" data-speaking={speaking || undefined}>
          <button
            type="button"
            className="icon attach"
            onClick={() => picking.current?.click()}
            aria-label={t("attach.add")}
            data-tip={t("attach.add")}
          >
            <Paperclip size={18} />
          </button>
          <input
            ref={picking}
            type="file"
            multiple
            hidden
            onChange={(event) => {
              add([...(event.target.files ?? [])]);
              event.target.value = ""; // so that the same file can be chosen again
              area.current?.focus();
            }}
          />
          {!plain && <Picker chat={chat} project={project} />}
          <Speak key={place} busy={setSpeaking} heard={heard} />
          {writing && chat && (
            <button
              key="stop"
              type="button"
              className="round"
              aria-label={t("box.stop")}
              data-tip={t("box.stop")}
              onClick={() => actions.stop(chat)}
            >
              <Square size={13} fill="currentColor" />
            </button>
          )}
          {!(writing && chat && !ready) && (
            <button
              key="send"
              type="submit"
              className="round"
              aria-label={t("box.send")}
              data-tip={t(writing && chat ? "ahead.when" : "box.send")}
              disabled={!ready || sending}
            >
              <ArrowUp size={19} strokeWidth={2.25} />
            </button>
          )}
        </div>
      </div>
      {!plain && <Below chat={chat} project={project} />}
    </form>
  );
}

/** Brings the cursor to where writing goes on. Text that was put there by itself leaves it at the start. */
function goOn(area: HTMLTextAreaElement | null) {
  if (!area) return;
  area.focus({ preventScroll: true });
  if (!area.selectionEnd) area.setSelectionRange(area.value.length, area.value.length);
}

/** Files that were copied in a file manager also come as a text with their places, which nobody wants to paste. */
function areFiles(text: string, count: number): boolean {
  const lines = text.split(/\r?\n/).filter((line) => line.trim() && !line.startsWith("#"));
  if (!lines.length) return false;
  if (lines.every((line) => /^file:\/\/\S+$/.test(line))) return true;
  return lines.length === count && lines.every((line) => /^(?:\/|[A-Z]:\\)/.test(line));
}

/** Files can be dropped anywhere in the window while there is a message box. Says whether some are held over it. */
function useDrop(add: (files: File[]) => void): boolean {
  const [over, setOver] = useState(false);
  const latest = useRef(add);
  latest.current = add;
  useEffect(() => {
    let away: ReturnType<typeof setTimeout> | undefined;
    const held = (event: DragEvent) => {
      if (!event.dataTransfer?.types.includes("Files")) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "copy";
      setOver(true);
      // Leaving the window isn't always told, but while files are held this comes several times a second.
      clearTimeout(away);
      away = setTimeout(() => setOver(false), 400);
    };
    const dropped = (event: DragEvent) => {
      clearTimeout(away);
      setOver(false);
      if (!event.dataTransfer?.files.length) return;
      event.preventDefault();
      latest.current([...event.dataTransfer.files]);
    };
    addEventListener("dragover", held);
    addEventListener("drop", dropped);
    return () => {
      clearTimeout(away);
      removeEventListener("dragover", held);
      removeEventListener("drop", dropped);
    };
  }, []);
  return over;
}
