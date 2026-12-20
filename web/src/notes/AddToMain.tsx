import { useId, useState } from "react";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { headings, save } from "../state/mainfile";
import { attempt, noting, say } from "../state/page";
import { get, useKnown } from "../state/store";
import { t } from "../words";

/** Says that something was added, and takes it out again if that was a mistake. */
export function sayAdded({ base, before }: { base: string; before?: number | null }) {
  const undo = before
    ? async () => {
        if (get().main.base !== base) return say(t("note.changed_since"));
        await attempt(actions.restoreMain(before, base));
      }
    : undefined;
  say(t("note.added"), undo);
}

/** Puts something from a chat into the main file, in the words and at the place the person wants. */
export function AddToMain() {
  const text = noting.use();
  return (
    <Sheet open={text !== null} close={() => noting.set(null)} title={t("note.add")}>
      {text !== null && <Form text={text} />}
    </Sheet>
  );
}

function Form({ text }: { text: string }) {
  const [value, setValue] = useState(text);
  const main = useKnown((known) => known.main.text);
  const places = headings(main);
  const [place, setPlace] = useState("");
  const id = useId();
  const add = async () => {
    const done = await attempt(
      save().then(() =>
        actions.addToMain(value.trim(), place === "" ? null : (places[Number(place)] ?? null)),
      ),
    );
    if (!done) return;
    noting.set(null);
    sayAdded(done);
  };
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault();
        void add();
      }}
    >
      <label className="line">
        <span>{t("note.text")}</span>
        <textarea
          className="input tall"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          rows={Math.min(10, Math.max(3, value.split("\n").length + 1))}
          dir="auto"
        />
      </label>
      <div className="line">
        <label htmlFor={id}>{t("note.place")}</label>
        <select id={id} className="select" value={place} onChange={(event) => setPlace(event.target.value)}>
          <option value="">{t("note.at_end")}</option>
          {places.map((name, index) => (
            <option key={name} value={index}>
              {t("note.under", { name })}
            </option>
          ))}
        </select>
      </div>
      <div className="buttons">
        <button type="submit" className="button main" disabled={!value.trim()}>
          {t("note.do_add")}
        </button>
      </div>
    </form>
  );
}
