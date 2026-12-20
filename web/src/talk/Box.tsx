import { ArrowUp, Paperclip, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Above, Below } from "../models/Around";
import { Picker } from "../models/Picker";
import { Grow } from "../pieces/Grow";
import * as actions from "../state/actions";
import { randomKey } from "../state/api";
import { attach, at as attachedAt, copiedPictures, MOST, put, settled, useAttached } from "../state/attached";
import { useChosen } from "../state/models";
import { attempt, finding, say } from "../state/page";
import { get, Problem, useKnown } from "../state/store";
import { problem, t } from "../words";
import { Blind, Chips } from "./Files";

/** What was typed but not sent, for each chat. */
const drafts = new Map<string, string>();
const keyboard = matchMedia("(hover: hover) and (pointer: fine)");

export function Box({
  chat,
  project = null,
  writing,
  plain,
  sent,
}: {
  chat: string | null;
  /** Where a new chat will belong. */
  project?: string | null;
  writing: boolean;
  /** Without the choice of a model, where there is no room for it. */
  plain?: boolean;
  sent: (chat: string) => void;
}) {
  const place = chat ?? (project ? `project ${project}` : "");
  const [text, setText] = useState(() => drafts.get(place) ?? "");
  const [trouble, setTrouble] = useState("");
  const [sending, setSending] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);
  const name = useKnown((known) => known.settings.name);
  const { choice } = useChosen(chat, project);
  const files = useAttached(place);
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
    setText(drafts.get(place) ?? "");
    setTrouble("");
  }
  useEffect(() => {
    if (keyboard.matches && place !== undefined) area.current?.focus({ preventScroll: true });
  }, [place]);
  useEffect(() => {
    if (!writing) setTrouble("");
  }, [writing]);

  // Typing anywhere means writing a message.
  useEffect(() => {
    const typed = (event: KeyboardEvent) => {
      const plain = event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey;
      const quiet =
        document.activeElement === document.body || document.activeElement?.closest(".conversation");
      if (plain && event.key !== " " && quiet && !finding.get()) area.current?.focus({ preventScroll: true });
    };
    addEventListener("keydown", typed);
    return () => removeEventListener("keydown", typed);
  }, []);

  const change = (value: string) => {
    if (value) drafts.set(place, value);
    else drafts.delete(place);
    setText(value);
    setTrouble("");
  };
  const add = (more: File[]) => {
    if (attachedAt(place).length + more.length > MOST) say(t("attach.most", { count: MOST }));
    attach(place, more);
  };
  const dropping = useDrop(add);
  const ready = Boolean(text.trim()) || files.some((one) => !one.problem);
  const send = async () => {
    const message = text.trim();
    if (!ready || sending) return;
    if (writing) return setTrouble(t("box.wait"));
    setSending(true);
    await settled(place);
    const along = attachedAt(place);
    if (at.current !== place || along.some((one) => one.problem)) {
      if (at.current === place) setTrouble(t("attach.broken"));
      return setSending(false);
    }
    const ids = along.flatMap((one) => (one.file ? [one.file.id] : []));
    const same = [message, ...ids].join(" ");
    if (key.current.text !== same) key.current = { text: same, key: randomKey() };
    const writes = { text: message, files: ids, key: key.current.key };
    put(place, []);
    change(""); // at once: what is written from now on belongs to the next message
    try {
      const to = chat ?? (await actions.startChat(writes, project));
      if (chat) await actions.send(chat, writes);
      key.current = { text: "", key: "" };
      const since = drafts.get(place);
      if (!chat && since) {
        drafts.set(to, since); // it goes along into the new chat
        drafts.delete(place);
      }
      sent(to);
      // Sending it means having read what is said above.
      if (choice?.model.away && !get().settings.cloud_known)
        void attempt(actions.changeSettings({ cloud_known: true }));
    } catch (error) {
      put(place, [...along, ...attachedAt(place)]);
      const since = drafts.get(place);
      if (message) drafts.set(place, since ? `${message}\n${since}` : message);
      if (at.current === place) {
        setText(drafts.get(place) ?? "");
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
          if (event.target instanceof HTMLElement && !event.target.closest("button")) area.current?.focus();
        }}
      >
        <Chips place={place} />
        <Grow
          ref={area}
          value={text}
          onChange={change}
          label={t("box.label")}
          hint={t("box.hint", { name })}
          onEnter={send}
        />
        <div className="row">
          <button
            type="button"
            className="icon attach"
            onClick={() => picking.current?.click()}
            aria-label={t("attach.add")}
            title={t("attach.add")}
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
          {writing && chat ? (
            <button
              key="stop"
              type="button"
              className="round"
              aria-label={t("box.stop")}
              title={t("box.stop")}
              onClick={() => actions.stop(chat)}
            >
              <Square size={13} fill="currentColor" />
            </button>
          ) : (
            <button
              key="send"
              type="submit"
              className="round"
              aria-label={t("box.send")}
              title={t("box.send")}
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
