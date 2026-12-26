/** Texts that the person uses again and again: the list in the settings, and the window for one of them. */
import { Plus, TextCursorInput, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { attempt, prompting, say } from "../state/page";
import { useKnown } from "../state/store";
import type { Prompt } from "../state/types";
import { t } from "../words";

export function SavedPrompts() {
  const all = useKnown((known) => known.prompts);
  return (
    <section id="prompts">
      <h2>{t("prompts.title")}</h2>
      <p className="soft">{t("prompts.why")}</p>
      <ul className="rows">
        {all.map((one) => (
          <li key={one.id}>
            <button type="button" onClick={() => prompting.set({ id: one.id })}>
              <TextCursorInput size={19} />
              <span className="two">
                <span className="one" dir="auto">
                  {one.name}
                </span>
                <small className="one" dir="auto">
                  {one.text}
                </small>
              </span>
            </button>
          </li>
        ))}
      </ul>
      <div className="buttons">
        <button type="button" className="button" onClick={() => prompting.set({ id: null })}>
          <Plus size={16} />
          {t("prompts.new")}
        </button>
      </div>
    </section>
  );
}

export function PromptSheet() {
  const now = prompting.use();
  const one = useKnown((known) => known.prompts.find((prompt) => prompt.id === now?.id));
  const close = () => prompting.set(null);
  return (
    <Sheet open={now !== null} close={close} title={t(now?.id ? "prompts.one" : "prompts.new")}>
      <Form key={now?.id} one={one} close={close} />
    </Sheet>
  );
}

function Form({ one, close }: { one: Prompt | undefined; close: () => void }) {
  const [name, setName] = useState(one?.name ?? "");
  const [text, setText] = useState(one?.text ?? "");
  const [missing, setMissing] = useState(false);
  const [busy, setBusy] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const save = async () => {
    if (!name.trim() || !text.trim()) {
      setMissing(true);
      return form.current?.querySelector<HTMLElement>(name.trim() ? "textarea" : "input")?.focus();
    }
    setBusy(true);
    const done = await attempt(
      one ? actions.changePrompt(one.id, name, text) : actions.addPrompt(name, text),
    );
    setBusy(false);
    if (done) close();
  };
  const remove = async () => {
    if (!one || !(await attempt(actions.removePrompt(one.id)))) return;
    close();
    say(t("prompts.deleted", { name: one.name }), () => attempt(actions.addPrompt(one.name, one.text)));
  };
  return (
    <form
      ref={form}
      className="form"
      onChange={() => setMissing(false)}
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <label className="line">
        <span>{t("prompts.name")}</span>
        <input
          className="input"
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={60}
          placeholder={t("prompts.name_example")}
          autoComplete="off"
          dir="auto"
        />
      </label>
      <label className="line">
        <span>{t("prompts.text")}</span>
        <textarea
          className="input tall"
          value={text}
          onChange={(event) => setText(event.target.value)}
          maxLength={20_000}
          rows={7}
          placeholder={t("prompts.text_example")}
          dir="auto"
        />
      </label>
      {missing && (
        <p className="refused" role="alert">
          {t("prompts.missing")}
        </p>
      )}
      <div className="buttons">
        {one && (
          <button type="button" className="button danger" onClick={remove}>
            <Trash2 size={16} />
            {t("chat.delete")}
          </button>
        )}
        <button type="submit" className="button main" disabled={busy}>
          {t("prompts.save")}
        </button>
      </div>
    </form>
  );
}
