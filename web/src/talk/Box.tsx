import { ArrowUp, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Grow } from "../pieces/Grow";
import * as actions from "../state/actions";
import { randomKey } from "../state/api";
import { finding } from "../state/page";
import { Problem, useKnown } from "../state/store";
import { problem, t } from "../words";

/** What was typed but not sent, for each chat. */
const drafts = new Map<string, string>();
const keyboard = matchMedia("(hover: hover) and (pointer: fine)");

export function Box({
  chat,
  writing,
  sent,
}: {
  chat: string | null;
  writing: boolean;
  sent: (chat: string) => void;
}) {
  const place = chat ?? "";
  const [text, setText] = useState(() => drafts.get(place) ?? "");
  const [trouble, setTrouble] = useState("");
  const [sending, setSending] = useState(false);
  const area = useRef<HTMLTextAreaElement>(null);
  const name = useKnown((known) => known.settings.name);
  // The same text gets the same key again, so trying twice never sends twice.
  const key = useRef({ text: "", key: "" });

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
  const send = async () => {
    const message = text.trim();
    if (!message || sending) return;
    if (writing) return setTrouble(t("box.wait"));
    if (key.current.text !== message) key.current = { text: message, key: randomKey() };
    setSending(true);
    try {
      const to = chat ?? (await actions.startChat(message, key.current.key));
      if (chat) await actions.send(chat, message, key.current.key);
      key.current = { text: "", key: "" };
      drafts.delete(place);
      setText("");
      setTrouble("");
      sent(to);
    } catch (error) {
      setTrouble(problem(error instanceof Problem ? error.code : "unknown"));
    }
    setSending(false);
  };
  return (
    <form
      className="box"
      onSubmit={(event) => {
        event.preventDefault();
        void send();
      }}
    >
      {trouble && (
        <p className="refused" role="alert">
          {trouble}
        </p>
      )}
      {/* biome-ignore lint/a11y/noStaticElementInteractions lint/a11y/useKeyWithClickEvents: a larger target for the field inside */}
      <div
        className="field"
        onClick={(event) => {
          if (event.target === event.currentTarget) area.current?.focus();
        }}
      >
        <Grow
          ref={area}
          value={text}
          onChange={change}
          label={t("box.label")}
          hint={t("box.hint", { name })}
          onEnter={send}
        />
        <div className="row">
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
              disabled={!text.trim() || sending}
            >
              <ArrowUp size={19} strokeWidth={2.25} />
            </button>
          )}
        </div>
      </div>
    </form>
  );
}
