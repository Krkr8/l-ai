import { Paperclip, Pencil, TextQuote } from "lucide-react";
import * as actions from "../state/actions";
import { randomKey } from "../state/api";
import { at, put } from "../state/attached";
import { attempt } from "../state/page";
import { useKnown } from "../state/store";
import { t } from "../words";
import { addToDraft, draftOf, keepQuotes, quotesOf } from "./drafts";
import { IconButton } from "./Message";

/** Puts it back in front of what the box has by now, to go on writing. */
async function takeBack(chat: string) {
  const ahead = (await attempt(actions.takeBack(chat)))?.ahead;
  if (!ahead) return; // it was just sent
  const files = ahead.files.map((file) => ({ key: randomKey(), name: file.name, size: file.size, file }));
  put(chat, [...files, ...at(chat)]);
  keepQuotes(chat, [...ahead.quotes.map((one) => ({ ...one, key: randomKey() })), ...quotesOf(chat)]);
  addToDraft(chat, [ahead.text, draftOf(chat)].filter(Boolean).join("\n\n"));
  dispatchEvent(new Event("reply-now"));
}

/** The next message, written while a reply was being written. It stands above the message box until it goes. */
export function NextMessage({ chat }: { chat: string }) {
  const ahead = useKnown((known) => known.talks[chat]?.ahead);
  const comes = useKnown((known) => {
    const about = known.chats.find((one) => one.id === chat);
    return Boolean(about?.writing || about?.waiting);
  });
  if (!ahead) return null;
  return (
    <section className="ahead" aria-label={t("ahead.label")}>
      {ahead.text && (
        <p className="written" dir="auto">
          {ahead.text}
        </p>
      )}
      {ahead.quotes.map((one) => (
        <p key={`${one.message} ${one.text} ${one.about}`} className="along">
          <TextQuote size={14} />
          <span className="one" dir="auto">
            {one.about || one.text}
          </span>
        </p>
      ))}
      {ahead.files.map((one) => (
        <p key={one.id} className="along">
          <Paperclip size={14} />
          <bdi className="one">{one.name}</bdi>
        </p>
      ))}
      <footer>
        <small role="status">{t(comes ? "ahead.when" : "ahead.not_yet")}</small>
        <IconButton label={t("ahead.back")} onClick={() => takeBack(chat)}>
          <Pencil size={16} />
        </IconButton>
        <button type="button" className="button" onClick={() => attempt(actions.sendAhead(chat))}>
          {t("ahead.now")}
        </button>
      </footer>
    </section>
  );
}
