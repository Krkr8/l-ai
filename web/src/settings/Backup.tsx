import { Archive, FolderOpen, RotateCcw } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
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
          accept=".zip,application/zip"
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
  | { at: "looked"; looked: Looked }
  | { at: "restoring"; looked: Looked }
  | { at: "done"; added: Looked["counts"] }
  | { at: "trouble"; text: string; detail: string };

const COUNTS = ["chats", "messages", "projects", "connectors", "scheduled", "reminders", "files"] as const;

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
    actions.lookAtBackup(file).then((looked) => setStep({ at: "looked", looked }), trouble);
  }, [file]);
  const restore = async (looked: Looked) => {
    setStep({ at: "restoring", looked });
    try {
      const done = await actions.restoreBackup(looked.token, looked.main === "ask" ? main : null);
      setStep({ at: "done", added: done.added });
    } catch (error) {
      trouble(error);
    }
  };
  const cancel = () => {
    if (step.at === "looked") void actions.forgetBackup(step.looked.token).catch(() => undefined);
    close();
  };

  if (step.at === "looking") return <p className="soft busy">{t("backup.looking", { name: file.name })}</p>;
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
