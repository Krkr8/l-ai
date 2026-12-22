import { Check, NotebookPen } from "lucide-react";
import { type MouseEvent, useState } from "react";
import { source } from "../connectors/Action";
import { meant } from "../pieces/click";
import * as actions from "../state/actions";
import { save } from "../state/mainfile";
import { attempt } from "../state/page";
import type { Part } from "../state/types";
import { t } from "../words";
import { sayAdded } from "./AddToMain";

/** A line the assistant would like to have in the main file. Only the button here puts it there. */
export function Suggestion({ message, part }: { message: string; part: Part }) {
  const [busy, setBusy] = useState(false);
  const { heading, state, from } = part.data ?? {};
  const decide = async (add: boolean, event: MouseEvent) => {
    if (!meant(event)) return;
    setBusy(true);
    const done = await attempt(save().then(() => actions.decide(message, part.id, add)));
    setBusy(false);
    if (done && add) sayAdded(done);
  };
  return (
    <section className="suggestion" data-state={state} aria-label={t("suggest.label")}>
      <p className="question">
        {state === "added" ? <Check size={16} /> : <NotebookPen size={16} />}
        {t(
          state === "added"
            ? "suggest.added"
            : state === "declined"
              ? "suggest.declined"
              : "suggest.question",
        )}
      </p>
      <blockquote dir="auto">{part.text}</blockquote>
      <p className="soft">{heading ? t("note.under", { name: heading }) : t("note.at_end")}</p>
      {state === "open" && typeof from === "string" && (
        <p className="soft">{t("suggest.from", { from: source(from) })}</p>
      )}
      {state === "open" && (
        <div className="buttons">
          <button
            type="button"
            className="button main"
            disabled={busy}
            onClick={(event) => decide(true, event)}
          >
            {t("suggest.yes")}
          </button>
          <button type="button" className="button" disabled={busy} onClick={(event) => decide(false, event)}>
            {t("suggest.no")}
          </button>
        </div>
      )}
    </section>
  );
}
