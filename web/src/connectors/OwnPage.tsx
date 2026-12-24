import { ArrowDownToLine, X } from "lucide-react";
import { useState } from "react";
import { Fetching, PYTHON } from "../models/Fetching";
import { Files } from "../models/Files";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { Problem } from "../state/api";
import { attempt, say } from "../state/page";
import { go } from "../state/route";
import { useHere, useKnown } from "../state/store";
import type { Connector } from "../state/types";
import { moment, problem, size, t, type Word } from "../words";
import { Field, NoKeyring } from "./Connect";
import { Switches } from "./ConnectorPage";
import { REPEATS } from "./own";
import { day } from "./values";

/** Whether something has to be there before it can be switched on. */
export const waitsFor = (one: Connector): Word | undefined =>
  one.built_in === "files" && !one.folder
    ? "own.no_folder"
    : one.built_in === "calendar" && !one.link
      ? "own.no_link"
      : one.built_in === "programs" && !one.ready
        ? "own.not_fetched"
        : undefined;

/** One of the tools that L-Ai brings along. */
export function Own({ connector }: { connector: Connector }) {
  const { name, built_in, used, instead } = connector;
  const here = useHere();
  const waits = waitsFor(connector);
  const only_there = built_in === "files" || built_in === "save" || built_in === "calendar";
  return (
    <>
      <h1>{name}</h1>
      <p>{t(`own.${built_in}_why` as Word)}</p>
      {instead && <p className="told">{t("own.instead", { name: instead })}</p>}
      {(built_in === "files" || built_in === "save") && <Place connector={connector} />}
      {built_in === "calendar" && <Calendar connector={connector} />}
      {built_in === "programs" && waits && <Fetch connector={connector} />}
      {!waits && <Switches connector={connector} />}
      {built_in === "reminders" && <Reminders />}
      <dl className="facts">
        <div>
          <dt>{t("connector.used")}</dt>
          <dd>{used ? moment(used) : t("connector.never")}</dd>
        </div>
      </dl>
      {!here && (only_there || (built_in === "programs" && waits)) && (
        <p className="soft">{t("devices.there")}</p>
      )}
      <p className="soft">
        <button type="button" className="link" onClick={() => go({ at: "activity" })}>
          {t("own.activity")}
        </button>
      </p>
    </>
  );
}

/** The folder that is read, or the one where new files are saved. */
function Place({ connector }: { connector: Connector }) {
  const { id, folder } = connector;
  const [choosing, setChoosing] = useState(false);
  const here = useHere();
  return (
    <div className="setting">
      <span>
        {t("own.folder")}
        <small>{folder ? <bdi>{folder}</bdi> : t("own.no_folder")}</small>
      </span>
      {here && (
        <button type="button" className="button" onClick={() => setChoosing(true)}>
          {t(folder ? "settings.folder_change" : "own.choose")}
        </button>
      )}
      <Sheet open={choosing} close={() => setChoosing(false)} title={t("own.choose")}>
        <Files
          want="folder"
          pick={async (path) => {
            if (await attempt(actions.changeConnector(id, { folder: path }))) setChoosing(false);
          }}
        />
      </Sheet>
    </div>
  );
}

function Calendar({ connector }: { connector: Connector }) {
  const { id, link } = connector;
  const [entering, setEntering] = useState(false);
  const here = useHere();
  return (
    <div className="setting">
      <span>
        {t("own.link")}
        <small>{link ? t("own.link_from", { host: link }) : t("own.no_link")}</small>
      </span>
      {here && link && (
        <button
          type="button"
          className="button"
          onClick={async () => {
            if (await attempt(actions.changeConnector(id, { link: null }))) say(t("own.link_gone"));
          }}
        >
          {t("settings.remove")}
        </button>
      )}
      {here && (
        <button type="button" className="button" onClick={() => setEntering(true)}>
          {t(link ? "settings.folder_change" : "own.link_enter")}
        </button>
      )}
      <Sheet open={entering} close={() => setEntering(false)} title={t("own.link")}>
        <EnterLink id={id} done={() => setEntering(false)} />
      </Sheet>
    </div>
  );
}

function EnterLink({ id, done }: { id: string; done: () => void }) {
  const [link, setLink] = useState("");
  const [trouble, setTrouble] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    setTrouble("");
    try {
      await actions.changeConnector(id, { link: link.trim() });
      say(t("own.link_works"));
      return done();
    } catch (error) {
      setTrouble(error instanceof Problem ? error.code : "unknown");
    }
    setBusy(false);
  };
  if (trouble === "no_keyring") return <NoKeyring again={save} />;
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault();
        if (!busy) void save();
      }}
    >
      <p className="soft">{t("own.link_why")}</p>
      <ul className="ways">
        <li>{t("own.link_google")}</li>
        <li>{t("own.link_apple")}</li>
        <li>{t("own.link_outlook")}</li>
      </ul>
      <Field
        name={t("own.link")}
        value={link}
        change={(value) => {
          setLink(value);
          setTrouble("");
        }}
        secret
        first
      />
      {trouble && (
        <p className="refused" role="alert">
          {problem(trouble)}
        </p>
      )}
      <div className="buttons">
        <button type="submit" className="button main" disabled={!link.trim() || busy}>
          {t(busy ? "own.link_trying" : "own.link_use")}
        </button>
      </div>
    </form>
  );
}

function Fetch({ connector }: { connector: Connector }) {
  const { id, size: bytes = 0 } = connector;
  const on_its_way = useKnown((known) => known.downloads.find((one) => one.id === PYTHON));
  const here = useHere();
  if (on_its_way)
    return (
      <div className="offer">
        <Fetching one={on_its_way} />
      </div>
    );
  return (
    <div className="setting">
      <span>
        {t("own.not_fetched")}
        <small>{t("own.fetch_why", { size: size(bytes) })}</small>
      </span>
      {here && (
        <button type="button" className="button main" onClick={() => attempt(actions.fetchFor(id))}>
          <ArrowDownToLine size={16} />
          {t("offer.get")}
        </button>
      )}
    </div>
  );
}

function Reminders() {
  const all = useKnown((known) => known.reminders);
  return (
    <section>
      <h2>{t("own.next_ones")}</h2>
      {!all.length && <p className="soft">{t("own.no_reminders")}</p>}
      <ul className="reminders">
        {all.map((one) => {
          const again = REPEATS[one.again];
          return (
            <li key={one.id}>
              <span className="two">
                <span className="one" dir="auto">
                  {one.text}
                </span>
                <small>
                  <time dateTime={one.at}>{day(one.at)}</time>
                  {again && `${t("value.comma")}${t(again)}`}
                </small>
              </span>
              <button
                type="button"
                className="icon"
                aria-label={t("own.forget", { text: one.text })}
                data-tip={t("settings.remove")}
                onClick={() => attempt(actions.removeReminder(one.id))}
              >
                <X size={16} />
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
