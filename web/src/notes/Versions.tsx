import { useEffect, useMemo, useState } from "react";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { save } from "../state/mainfile";
import { attempt, say } from "../state/page";
import { get, useKnown } from "../state/store";
import type { MainVersion } from "../state/types";
import { t, type Word, when } from "../words";

/** Every state the main file was in, also those that weren't kept after a conflict. */
export function Versions({ open, close }: { open: boolean; close: () => void }) {
  const [chosen, setChosen] = useState<MainVersion | null>(null);
  useEffect(() => {
    if (open) setChosen(null);
  }, [open]);
  return (
    <Sheet
      open={open}
      close={close}
      title={chosen ? when(chosen.when, true) : t("main.versions")}
      back={chosen ? () => setChosen(null) : undefined}
    >
      {chosen ? <One version={chosen} close={close} /> : <List choose={setChosen} />}
    </Sheet>
  );
}

function List({ choose }: { choose: (version: MainVersion) => void }) {
  const [all, setAll] = useState<MainVersion[]>();
  const base = useKnown((known) => known.main.base);
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new state means a new version
  useEffect(() => {
    void attempt(save().then(actions.mainVersions)).then((found) => found && setAll(found.versions));
  }, [base]);
  if (!all) return null;
  const now = all.findIndex((one) => one.by !== "not_saved" && one.by !== "from_backup");
  return (
    <ul className="rows versions-list">
      {all.map((one, index) => (
        <li key={one.id}>
          <button type="button" onClick={() => choose(one)}>
            <span className="two">
              <span>{when(one.when, true)}</span>
              <small>{t(index === now ? "version.now" : (`version.${one.by}` as Word))}</small>
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function One({ version, close }: { version: MainVersion; close: () => void }) {
  const [text, setText] = useState<string>();
  const now = useKnown((known) => known.main.text);
  useEffect(() => {
    void attempt(actions.mainVersion(version.id)).then((found) => found && setText(found.text));
  }, [version.id]);
  const lines = useMemo(() => {
    const there = new Set(now.split("\n").map((line) => line.trim()));
    return text
      ?.split("\n")
      .map((line) => ({ line, other: Boolean(line.trim()) && !there.has(line.trim()) }));
  }, [text, now]);
  if (!lines) return null;
  const some = lines.some((one) => one.other);
  const back = async () => {
    if (!(await attempt(actions.restoreMain(version.id, get().main.base)))) return;
    say(t("version.back_done"));
    close();
  };
  return (
    <>
      <p className="soft">{t(text === now ? "version.same" : some ? "version.marked" : "version.less")}</p>
      <div className="version-text">
        {lines.map(({ line, other }, index) => (
          <p key={index} dir="auto" data-other={other || undefined}>
            {line || "\u200b"}
          </p>
        ))}
      </div>
      {text !== now && (
        <div className="buttons end">
          <button type="button" className="button main" onClick={back}>
            {t("version.back")}
          </button>
        </div>
      )}
    </>
  );
}
