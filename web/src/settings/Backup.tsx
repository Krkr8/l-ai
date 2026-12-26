import { Archive, FolderOpen, RotateCcw } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { NoKeyring } from "../connectors/Connect";
import { Files } from "../models/Files";
import { Toggle } from "../models/Picker";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { Problem } from "../state/api";
import { shared } from "../state/little";
import { attempt } from "../state/page";
import { go } from "../state/route";
import { get, useKnown } from "../state/store";
import type { Backup, Looked } from "../state/types";
import { moment, number, problem, t } from "../words";

/** Everything the person made, in one file: made here, restored here or on another computer. */
export function Backups() {
  const backup = useKnown((known) => known.backup);
  return (
    <section id="backup">
      <h2>{t("backup.title")}</h2>
      {backup ? <Here backup={backup} /> : <p className="soft">{t("backup.only_there")}</p>}
    </section>
  );
}

/** Where the backups go. Another disk is a better place than this one, so it can be chosen here. */
export function Folder({ folder }: { folder: string }) {
  const [choosing, setChoosing] = useState(false);
  return (
    <>
      <div className="setting">
        <span>
          {t("backup.folder")}
          <small>
            <bdi>{folder}</bdi>
          </small>
        </span>
        <button type="button" className="button" onClick={() => setChoosing(true)}>
          {t("settings.folder_change")}
        </button>
      </div>
      <Sheet open={choosing} close={() => setChoosing(false)} title={t("backup.folder")}>
        <Files
          want="folder"
          pick={async (path) => {
            if (await attempt(actions.changeSettings({ backup_folder: path }))) setChoosing(false);
          }}
        />
      </Sheet>
    </>
  );
}

function Password({ on }: { on: boolean }) {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  return (
    <>
      <div className="setting">
        <span>
          {t("backup.password")}
          <small>{t(on ? "backup.password_on" : "backup.password_off")}</small>
        </span>
        <button type="button" className="button" onClick={() => setOpen(true)}>
          {t(on ? "settings.folder_change" : "backup.password_set")}
        </button>
      </div>
      <Sheet open={open} close={close} title={t("backup.password")}>
        <NewPassword on={on} done={close} />
      </Sheet>
    </>
  );
}

function NewPassword({ on, done }: { on: boolean; done: () => void }) {
  const [first, setFirst] = useState("");
  const [again, setAgain] = useState("");
  const [trouble, setTrouble] = useState<string>();
  const save = async (password: string | null) => {
    try {
      await actions.protectBackups(password);
      done();
    } catch (error) {
      setTrouble(error instanceof Problem ? error.code : "unknown");
    }
  };
  if (trouble === "no_keyring") return <NoKeyring again={() => save(first)} />;
  return (
    <form
      className="form"
      onChange={() => setTrouble(undefined)}
      onSubmit={(event) => {
        event.preventDefault();
        if (first !== again) setTrouble("password_differs");
        else void save(first);
      }}
    >
      <p>{t("backup.password_why")}</p>
      <label className="line">
        <span>{t(on ? "backup.password_new" : "backup.password_field")}</span>
        <input
          className="input"
          type="password"
          autoComplete="new-password"
          value={first}
          onChange={(event) => setFirst(event.target.value)}
          // biome-ignore lint/a11y/noAutofocus: the window was opened to fill this in
          autoFocus
        />
      </label>
      <label className="line">
        <span>{t("backup.password_again")}</span>
        <input
          className="input"
          type="password"
          autoComplete="new-password"
          value={again}
          onChange={(event) => setAgain(event.target.value)}
        />
      </label>
      {trouble && (
        <p className="refused" role="alert">
          {problem(trouble)}
        </p>
      )}
      <p className="soft">{t("backup.password_older")}</p>
      <div className="buttons">
        {on && (
          <button type="button" className="button" onClick={() => save(null)}>
            {t("backup.password_remove")}
          </button>
        )}
        <button type="submit" className="button main" disabled={!first || !again}>
          {t("backup.password_save")}
        </button>
      </div>
    </form>
  );
}

function Here({ backup }: { backup: Backup }) {
  const weekly = useKnown((known) => known.settings.weekly_backups);
  const [made, setMade] = useState<actions.Saved>();
  const [file, setFile] = useState<File>();
  const picking = useRef<HTMLInputElement>(null);
  const base = useId();
  const make = async () => {
    setMade(undefined);
    const found = await attempt(actions.makeBackup());
    if (found) setMade(found);
  };
  return (
    <>
      <p className="soft">{t("backup.what")}</p>
      <Folder folder={backup.folder} />
      <Password on={backup.protected} />
      <div className="setting">
        <label htmlFor={`${base}-weekly`}>
          {t("backup.weekly")}
          <small>{t("backup.weekly_why")}</small>
        </label>
        <Toggle
          id={`${base}-weekly`}
          on={weekly}
          change={(on) => attempt(actions.changeSettings({ weekly_backups: on }))}
        />
      </div>
      {backup.problem && (
        <p className="refused" role="alert">
          {t("backup.weekly_failed", { why: problem(backup.problem) })}
        </p>
      )}
      <div className="buttons">
        <button type="button" className="button main" onClick={make} disabled={backup.busy}>
          <Archive size={16} />
          {t(backup.busy ? "backup.making" : "backup.make")}
        </button>
        <button type="button" className="button" onClick={() => picking.current?.click()}>
          <RotateCcw size={16} />
          {t("backup.restore")}
        </button>
        <input
          ref={picking}
          type="file"
          accept=".zip,.age,application/zip"
          hidden
          onChange={(event) => {
            setFile(event.target.files?.[0]);
            event.target.value = ""; // the same file can be chosen again
          }}
        />
      </div>
      {made ? (
        <p className="saved" role="status">
          <span>{t("backup.saved", { name: made.name })}</span>{" "}
          <button type="button" className="link" onClick={() => attempt(actions.showSaved(made.path))}>
            <FolderOpen size={15} />
            {t("backup.show")}
          </button>
        </p>
      ) : (
        backup.last && <p className="soft">{t("backup.last", { when: moment(backup.last) })}</p>
      )}
      <Sheet open={file !== undefined} close={() => setFile(undefined)} title={t("backup.restore_title")}>
        {file && <Restore file={file} close={() => setFile(undefined)} />}
      </Sheet>
    </>
  );
}

type Step =
  | { at: "looking" }
  | { at: "locked"; token: string }
  | { at: "looked"; looked: Looked }
  | { at: "restoring"; looked: Looked }
  | { at: "done"; added: Looked["counts"]; protected: boolean | null }
  | { at: "trouble"; text: string; detail: string };

const COUNTS = [
  "chats",
  "messages",
  "projects",
  "connectors",
  "scheduled",
  "reminders",
  "prompts",
  "files",
] as const;

function Restore({ file, close }: { file: File; close: () => void }) {
  const [step, setStep] = useState<Step>({ at: "looking" });
  const [main, setMain] = useState<"take" | "keep">("keep");
  const started = useRef(false);
  const trouble = (error: unknown) => {
    const code = error instanceof Problem ? error.code : "unknown";
    const detail =
      error instanceof Problem ? String((error.facts as { detail?: string } | null)?.detail ?? "") : "";
    setStep({ at: "trouble", text: problem(code), detail });
  };
  // biome-ignore lint/correctness/useExhaustiveDependencies: once for each file
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    actions
      .lookAtBackup(file)
      .then(
        (looked) =>
          setStep("locked" in looked ? { at: "locked", token: looked.token } : { at: "looked", looked }),
        trouble,
      );
  }, [file]);
  const restore = async (looked: Looked) => {
    setStep({ at: "restoring", looked });
    try {
      const done = await actions.restoreBackup(looked.token, looked.main === "ask" ? main : null);
      setStep({ at: "done", added: done.added, protected: done.protected });
    } catch (error) {
      trouble(error);
    }
  };
  const cancel = () => {
    const token = step.at === "looked" ? step.looked.token : step.at === "locked" ? step.token : null;
    if (token) void actions.forgetBackup(token).catch(() => undefined);
    close();
  };

  if (step.at === "looking") return <p className="soft busy">{t("backup.looking", { name: file.name })}</p>;
  if (step.at === "locked")
    return (
      <Unlock
        token={step.token}
        opened={(looked) => setStep({ at: "looked", looked })}
        failed={trouble}
        cancel={cancel}
      />
    );
  if (step.at === "trouble")
    return (
      <div className="restore">
        <p className="refused" role="alert">
          {step.text}
        </p>
        {step.detail && (
          <p className="detail" dir="ltr">
            {step.detail}
          </p>
        )}
        <div className="buttons">
          <button type="button" className="button" onClick={close}>
            {t("add.close")}
          </button>
        </div>
      </div>
    );
  if (step.at === "done") {
    const nothing = COUNTS.every((name) => !step.added[name]);
    return (
      <div className="restore">
        <p>{t(nothing ? "backup.nothing_new" : "backup.done")}</p>
        {!nothing && <Counts counts={step.added} />}
        {step.added.connectors > 0 && <p className="soft">{t("backup.sign_in_again")}</p>}
        {step.protected !== null && (
          <p className="soft">{t(step.protected ? "backup.password_same" : "backup.password_none")}</p>
        )}
        <div className="buttons">
          <button type="button" className="button main" onClick={close}>
            {t("backup.fine")}
          </button>
        </div>
      </div>
    );
  }
  const { looked } = step;
  return (
    <div className="restore">
      <p>
        {looked.made_at
          ? t("backup.made", { when: moment(looked.made_at), by: looked.made_by || "L-Ai" })
          : t("backup.made_by", { by: looked.made_by || "L-Ai" })}
      </p>
      <Counts counts={looked.counts} />
      {looked.main === "ask" && (
        <fieldset className="choices">
          <legend>{t("backup.main")}</legend>
          {(["keep", "take"] as const).map((one) => (
            <label key={one}>
              <input type="radio" name="main" checked={main === one} onChange={() => setMain(one)} />
              <span>
                {t(`backup.main_${one}`)}
                <small>{t(`backup.main_${one}_why`)}</small>
              </span>
            </label>
          ))}
        </fieldset>
      )}
      <p className="soft">{t("backup.adds_only")}</p>
      <p className="soft">{t("backup.no_keys")}</p>
      <div className="buttons">
        <button type="button" className="button" onClick={cancel}>
          {t("message.cancel")}
        </button>
        <button
          type="button"
          className="button main"
          onClick={() => restore(looked)}
          disabled={step.at === "restoring"}
        >
          {t(step.at === "restoring" ? "backup.restoring" : "backup.do_restore")}
        </button>
      </div>
    </div>
  );
}

type UnlockProps = {
  token: string;
  opened: (looked: Looked) => void;
  failed: (error: unknown) => void;
  cancel: () => void;
};

function Unlock({ token, opened, failed, cancel }: UnlockProps) {
  const [password, setPassword] = useState("");
  const [state, setState] = useState<"asking" | "busy" | "wrong">("asking");
  const open = async () => {
    setState("busy");
    try {
      opened(await actions.openBackup(token, password));
    } catch (error) {
      if (error instanceof Problem && error.code === "wrong_password") setState("wrong");
      else failed(error);
    }
  };
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault();
        if (state !== "busy") void open();
      }}
    >
      <p>{t("backup.locked")}</p>
      <label className="line">
        <span>{t("backup.password_field")}</span>
        <input
          className="input"
          type="password"
          autoComplete="off"
          value={password}
          onChange={(event) => {
            setPassword(event.target.value);
            setState("asking");
          }}
          // biome-ignore lint/a11y/noAutofocus: the only thing to do here
          autoFocus
        />
      </label>
      {state === "wrong" && (
        <p className="refused" role="alert">
          {problem("wrong_password")}
        </p>
      )}
      <div className="buttons">
        <button type="button" className="button" onClick={cancel}>
          {t("message.cancel")}
        </button>
        <button type="submit" className="button main" disabled={!password || state === "busy"}>
          {t(state === "busy" ? "backup.opening" : "backup.open")}
        </button>
      </div>
    </form>
  );
}

const Counts = ({ counts }: { counts: Looked["counts"] }) => (
  <dl className="counts">
    {COUNTS.filter((name) => counts[name] > 0).map((name) => (
      <div key={name}>
        <dt>{t(`backup.count_${name}`)}</dt>
        <dd>{number(counts[name])}</dd>
      </div>
    ))}
  </dl>
);

/** It stays read also when the page changes from the welcome to the app. */
const dismissed = shared(false);

/** When the data couldn't be read at the start: what happened, and the way back. */
export function Damaged() {
  const damaged = useKnown((known) => known.damaged);
  const read = dismissed.use();
  if (!damaged) return null;
  const done = (restore: boolean) => {
    dismissed.set(true);
    void actions.seenDamage().catch(() => undefined);
    if (restore) {
      if (!get().settings.welcomed) void actions.changeSettings({ welcomed: true });
      go({ at: "settings", part: "backup" });
    }
  };
  return (
    <Sheet open={!read} close={() => done(false)} title={t("damaged.title")}>
      <div className="restore">
        <p>{t("damaged.text")}</p>
        <p className="detail" dir="ltr">
          {damaged.kept}
        </p>
        <p>{t("damaged.backup")}</p>
        <div className="buttons">
          <button type="button" className="button" onClick={() => done(false)}>
            {t("damaged.fresh")}
          </button>
          <button type="button" className="button main" onClick={() => done(true)}>
            {t("damaged.restore")}
          </button>
        </div>
      </div>
    </Sheet>
  );
}
