import { useEffect, useRef, useState } from "react";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { Problem } from "../state/api";
import { attempt } from "../state/page";
import { useKnown } from "../state/store";
import type { Brought, Export } from "../state/types";
import { day, number, problem, t } from "../words";

/** Chats that somebody had with another assistant, from the file that it gives out. */
export function ImportChats() {
  const here = useKnown((known) => known.here);
  const going = useKnown((known) => known.importing);
  const [file, setFile] = useState<File>();
  const [done, setDone] = useState<Brought>();
  const picking = useRef<HTMLInputElement>(null);
  if (!here) return null;
  const add = async (token: string) => {
    setFile(undefined);
    setDone(await attempt(actions.addExport(token)));
  };
  return (
    <>
      <div className="setting">
        <span>
          {t("import.title")}
          {going ? (
            <small role="status">
              {t("import.adding", { done: number(going.done), of: number(going.of) })}
            </small>
          ) : (
            <small>{t("import.why")}</small>
          )}
        </span>
        {going ? (
          <button type="button" className="button" onClick={() => attempt(actions.stopAdding())}>
            {t("import.stop")}
          </button>
        ) : (
          <button type="button" className="button" onClick={() => picking.current?.click()}>
            {t("import.choose")}
          </button>
        )}
        <input
          ref={picking}
          type="file"
          accept=".zip,.json,application/zip,application/json"
          hidden
          onChange={(event) => {
            setDone(undefined);
            setFile(event.target.files?.[0]);
            event.target.value = ""; // the same file can be chosen again
          }}
        />
      </div>
      {done && !going && (
        <p className="saved" role="status">
          {said(done).join(" ")}
        </p>
      )}
      <Sheet open={file !== undefined} close={() => setFile(undefined)} title={t("import.add_title")}>
        {file && <Look file={file} add={add} close={() => setFile(undefined)} />}
      </Sheet>
    </>
  );
}

function said({ chats, messages, missing, stopped }: Brought): string[] {
  const found = [];
  if (chats) found.push(t("import.done", { count: chats }));
  else if (messages) found.push(t("import.more", { count: messages }));
  else if (!stopped) found.push(t("import.nothing"));
  if (missing) found.push(t("import.missing", { count: missing }));
  if (stopped) found.push(t("import.stopped"));
  return found;
}

function Look({ file, add, close }: { file: File; add: (token: string) => void; close: () => void }) {
  const [found, setFound] = useState<Export>();
  const [trouble, setTrouble] = useState("");
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    actions.lookAtExport(file).then(setFound, (error) => {
      setTrouble(problem(error instanceof Problem ? error.code : "unknown"));
    });
  }, [file]);
  const cancel = () => {
    if (found) void actions.forgetBackup(found.token).catch(() => undefined);
    close();
  };
  if (!trouble && !found) return <p className="soft busy">{t("backup.looking", { name: file.name })}</p>;
  if (!found?.chats)
    return (
      <div className="restore">
        <p className="refused" role="alert">
          {trouble || t("import.none")}
        </p>
        <div className="buttons">
          <button type="button" className="button" onClick={cancel}>
            {t("add.close")}
          </button>
        </div>
      </div>
    );
  return (
    <div className="restore">
      <p>
        {t("import.found", {
          count: found.chats,
          source: found.source,
          first: day(found.first ?? 0),
          last: day(found.last ?? 0),
        })}
      </p>
      {found.here > 0 && <p>{t("import.here", { count: found.here })}</p>}
      {found.left > 0 && <p>{t("import.left", { count: found.left })}</p>}
      <p className="soft">{t("import.what")}</p>
      <p className="soft">{t("import.local")}</p>
      <div className="buttons">
        <button type="button" className="button" onClick={cancel}>
          {t("message.cancel")}
        </button>
        <button type="button" className="button main" onClick={() => add(found.token)}>
          {t("import.add")}
        </button>
      </div>
    </div>
  );
}
