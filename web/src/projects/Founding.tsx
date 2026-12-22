import { useRef, useState } from "react";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { attempt, drawer, founding } from "../state/page";
import { go } from "../state/route";
import { t } from "../words";

/** Making a project. When it was asked for from the menu of a chat, that chat goes into it. */
export function Founding() {
  const now = founding.use();
  return (
    <Sheet open={now !== null} close={() => founding.set(null)} title={t("project.new")}>
      <Form chat={now?.chat ?? null} />
    </Sheet>
  );
}

function Form({ chat }: { chat: string | null }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [missing, setMissing] = useState(false);
  const field = useRef<HTMLInputElement>(null);
  const make = async () => {
    if (!name.trim()) {
      setMissing(true);
      return field.current?.focus();
    }
    setBusy(true);
    const project = await attempt(actions.createProject(name.trim()));
    setBusy(false);
    if (!project) return;
    founding.set(null);
    if (chat) return void attempt(actions.changeChat(chat, { project: project.id }));
    drawer.set(false);
    go({ at: "project", project: project.id });
  };
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault();
        void make();
      }}
    >
      <p className="soft">{t("project.why")}</p>
      <label className="line">
        <span>{t("project.name")}</span>
        <input
          className="input"
          ref={field}
          value={name}
          onChange={(event) => {
            setName(event.target.value);
            setMissing(false);
          }}
          maxLength={80}
          placeholder={t("project.example")}
          autoComplete="off"
          dir="auto"
        />
      </label>
      {missing && (
        <p className="refused" role="alert">
          {t("project.missing_name")}
        </p>
      )}
      <div className="buttons">
        <button type="submit" className="button main" disabled={busy}>
          {t("project.make")}
        </button>
      </div>
    </form>
  );
}
