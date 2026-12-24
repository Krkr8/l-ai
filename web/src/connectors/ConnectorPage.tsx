import { ChevronLeft, KeyRound, LogOut, RotateCw, Trash2 } from "lucide-react";
import { type ReactNode, useEffect, useId, useState } from "react";
import { Files } from "../models/Files";
import { Toggle } from "../models/Picker";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { Problem } from "../state/api";
import { attempt, connecting, say } from "../state/page";
import { go } from "../state/route";
import { useHere, useKnown } from "../state/store";
import type { Connector } from "../state/types";
import { Top } from "../Top";
import { moment, t, type Word } from "../words";
import { connectProblem, Field } from "./Connect";
import { Tools } from "./Tools";

/** Everything about one connector. After months, this has to say what it is and what it may do. */
export function ConnectorPage({ id }: { id: string }) {
  const connector = useKnown((known) => known.connectors.find((one) => one.id === id));
  const loaded = useKnown((known) => known.loaded);
  return (
    <main className="talk">
      <Top>
        <button type="button" className="title" onClick={() => go({ at: "settings", part: "connectors" })}>
          <ChevronLeft size={17} className="turns" />
          {t("connector.back")}
        </button>
      </Top>
      <div className="settings">
        <div className="column">
          {connector ? (
            connector.built_in ? (
              <Own key={id} connector={connector} />
            ) : (
              <Shown key={id} connector={connector} />
            )
          ) : (
            loaded && <p className="soft">{t("connector.gone")}</p>
          )}
        </div>
      </div>
    </main>
  );
}

/** How it stands, in a few words, also for the list in Settings. */
export function stateOf(one: Connector): string {
  if (one.built_in === "files" && !one.folder) return t("own.no_folder");
  if (one.instead) return t("own.instead", { name: one.instead });
  if (!one.on) return t("connector.off");
  if (one.built_in) return one.folder ?? t(`own.${one.built_in}_short` as Word);
  if (one.state === "sign_in")
    return t(one.problem === "sign_in_ended" ? "connector.state_ended" : "connector.state_sign_in");
  if (one.state === "problem") return connectProblem(one.problem ?? "unknown", one.name);
  if (one.state === "unseen")
    return one.confirmed
      ? t(one.unseen === 1 ? "connector.state_new_one" : "connector.state_new", { count: one.unseen })
      : t("connector.state_unseen");
  return one.count === 1 ? t("connector.tool_one") : t("connector.tool_count", { count: one.count });
}

function Shown({ connector }: { connector: Connector }) {
  const { id, name, state, on } = connector;
  return (
    <>
      <Name connector={connector} />
      {on && state !== "ready" && <Todo connector={connector} />}
      <dl className="facts">
        <Fact name={t("connect.address")}>
          <bdi dir="ltr">{connector.address}</bdi>
        </Fact>
        {connector.server && connector.server !== name && (
          <Fact name={t("connector.server")}>
            <bdi>{connector.server}</bdi>
          </Fact>
        )}
        <Fact name={t("connector.access")}>
          {connector.signed === "token"
            ? t("connector.access_token")
            : state === "sign_in"
              ? t("connector.access_missing")
              : connector.signed === "yes"
                ? t("connector.access_signed")
                : t("connector.access_open")}
        </Fact>
        <Fact name={t("connector.added")}>{moment(connector.created)}</Fact>
        <Fact name={t("connector.used")}>
          {connector.used ? moment(connector.used) : t("connector.never")}
        </Fact>
      </dl>
      <Switches connector={connector} />
      <ToolList connector={connector} />
      <Ways connector={connector} />
      <p className="soft">
        <button type="button" className="link" onClick={() => go({ at: "activity" })} key={id}>
          {t("connector.activity")}
        </button>
      </p>
    </>
  );
}

/** One of the tools that L-Ai brings along. */
function Own({ connector }: { connector: Connector }) {
  const { id, name, built_in, folder, used, instead } = connector;
  const [choosing, setChoosing] = useState(false);
  const here = useHere();
  return (
    <>
      <h1>{name}</h1>
      <p>{t(`own.${built_in}_why` as Word)}</p>
      {instead && <p className="told">{t("own.instead", { name: instead })}</p>}
      {built_in === "files" && (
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
        </div>
      )}
      {(built_in !== "files" || folder) && <Switches connector={connector} />}
      <dl className="facts">
        <Fact name={t("connector.used")}>{used ? moment(used) : t("connector.never")}</Fact>
      </dl>
      {!here && built_in === "files" && <p className="soft">{t("devices.there")}</p>}
      <p className="soft">
        <button type="button" className="link" onClick={() => go({ at: "activity" })}>
          {t("own.activity")}
        </button>
      </p>
      <Sheet open={choosing} close={() => setChoosing(false)} title={t("own.choose")}>
        <Files
          want="folder"
          pick={async (path) => {
            if (await attempt(actions.changeConnector(id, { folder: path }))) setChoosing(false);
          }}
        />
      </Sheet>
    </>
  );
}

const Fact = ({ name, children }: { name: string; children: ReactNode }) => (
  <div>
    <dt>{name}</dt>
    <dd>{children}</dd>
  </div>
);

function Name({ connector }: { connector: Connector }) {
  const { id, name } = connector;
  const [text, setText] = useState(name);
  const [trouble, setTrouble] = useState("");
  useEffect(() => setText(name), [name]);
  const save = async () => {
    const wanted = text.trim();
    setTrouble("");
    if (!wanted || wanted === name) return setText(name);
    try {
      await actions.changeConnector(id, { name: wanted });
    } catch (error) {
      setTrouble(connectProblem(error instanceof Problem ? error.code : "unknown"));
    }
  };
  return (
    <h1>
      <input
        className="title-input"
        value={text}
        maxLength={40}
        dir="auto"
        aria-label={t("connect.name")}
        onChange={(event) => setText(event.target.value)}
        onBlur={save}
        onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
      />
      {trouble && (
        <span className="refused" role="alert">
          {trouble}
        </span>
      )}
    </h1>
  );
}

/** What stands in the way, and the one thing to do about it. */
function Todo({ connector }: { connector: Connector }) {
  const { id, name, state, problem, signed } = connector;
  const [busy, setBusy] = useState(false);
  const [token, setToken] = useState(false);
  const here = useHere();
  const words =
    state === "sign_in" && signed === "token"
      ? t("connect.wrong_token", { name })
      : state === "unseen"
        ? t(connector.confirmed ? "connect.look_again" : "connector.todo_unseen", { name })
        : connectProblem(problem ?? "sign_in", name);
  const act = async () => {
    if (state === "problem") {
      setBusy(true);
      await attempt(actions.lookAtConnector(id));
      setBusy(false);
    } else if (signed === "token" && state === "sign_in") setToken(true);
    else connecting.set({ id, at_once: true });
  };
  return (
    <div className="told" role="status">
      <p>{words}</p>
      {here || state === "problem" ? (
        <div className="buttons">
          <button type="button" className="button main" onClick={act} disabled={busy}>
            {state === "problem"
              ? t("add.again")
              : state === "unseen"
                ? t("connector.look_at_tools")
                : t(signed === "token" ? "connector.new_token" : "connector.sign_in")}
          </button>
        </div>
      ) : (
        <p>{t("devices.there")}</p>
      )}
      <NewToken connector={connector} open={token} close={() => setToken(false)} />
    </div>
  );
}

function Switches({ connector }: { connector: Connector }) {
  const { id, on, local_only, only_asked, mail, built_in } = connector;
  const base = useId();
  const change = (changes: Parameters<typeof actions.changeConnector>[1]) =>
    attempt(actions.changeConnector(id, changes));
  return (
    <section>
      <div className="setting">
        <label htmlFor={`${base}-on`}>
          {t("connector.on")}
          <small>{t("connector.on_why")}</small>
        </label>
        <Toggle id={`${base}-on`} on={on} change={(value) => change({ on: value })} />
      </div>
      <div className="setting">
        <label htmlFor={`${base}-local`}>
          {t("connector.local_only")}
          <small>{t(mail ? "connector.local_only_mail" : "connector.local_only_why")}</small>
        </label>
        <Toggle id={`${base}-local`} on={local_only} change={(value) => change({ local_only: value })} />
      </div>
      {(!built_in || built_in === "web") && (
        <div className="setting">
          <label htmlFor={`${base}-asked`}>
            {t("connector.only_asked")}
            <small>{t("connector.only_asked_why")}</small>
          </label>
          <Toggle id={`${base}-asked`} on={only_asked} change={(value) => change({ only_asked: value })} />
        </div>
      )}
    </section>
  );
}

function ToolList({ connector }: { connector: Connector }) {
  const here = useHere();
  const { id, count, changing, unseen } = connector;
  const [found, setFound] = useState<actions.FullConnector>();
  // biome-ignore lint/correctness/useExhaustiveDependencies: the numbers say that something about the tools changed
  useEffect(() => {
    actions.connector(id).then(setFound, () => {});
  }, [id, count, changing, unseen]);
  const tools = found?.tools.filter((one) => one.state === "ok") ?? [];
  if (!tools.length) return null;
  return (
    <section>
      <h2>{t("connector.tools")}</h2>
      <Tools
        tools={tools}
        asks={connector.only_asked}
        change={
          !here
            ? undefined
            : async (tool, to) => {
                // It moves at once. If the engine says no, the next look puts it back.
                setFound(
                  (now) =>
                    now && {
                      ...now,
                      tools: now.tools.map((one) => (one.name === tool.name ? { ...one, ...to } : one)),
                    },
                );
                const next = await attempt(
                  actions.agreeToTools(id, { [tool.name]: { print: tool.print, ...to } }),
                );
                if (!next) void actions.connector(id).then(setFound, () => {});
              }
        }
      />
    </section>
  );
}

function Ways({ connector }: { connector: Connector }) {
  const here = useHere();
  const { id, name, signed, state } = connector;
  const scheduled = useKnown((known) => known.scheduled);
  const using = scheduled.filter((one) => one.lookups.some((other) => other.connector === id));
  const [token, setToken] = useState(false);
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const remove = async () => {
    setBusy(true);
    if (await attempt(actions.removeConnector(id))) {
      go({ at: "settings", part: "connectors" }, true);
      say(t("settings.removed", { name }));
    }
    setBusy(false);
  };
  return (
    <section>
      <div className="buttons">
        {state === "ready" && (
          <button
            type="button"
            className="button"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              const found = await attempt(actions.lookAtConnector(id));
              if (found?.state === "ready") say(t("connector.looked_again"));
              setBusy(false);
            }}
          >
            <RotateCw size={16} />
            {t("connector.look_again")}
          </button>
        )}
        {signed === "yes" && (
          <button type="button" className="button" onClick={() => attempt(actions.signOut(id))}>
            <LogOut size={16} />
            {t("connector.sign_out")}
          </button>
        )}
        {here && signed === "token" && (
          <button type="button" className="button" onClick={() => setToken(true)}>
            <KeyRound size={16} />
            {t("connector.new_token")}
          </button>
        )}
        <button type="button" className="button danger" onClick={() => setSure(true)}>
          <Trash2 size={16} />
          {t("settings.remove")}
        </button>
      </div>
      <NewToken connector={connector} open={token} close={() => setToken(false)} />
      <Sheet open={sure} close={() => setSure(false)} title={t("connector.remove_title", { name })}>
        <div className="form">
          <p>
            {signed && signed !== "no" && `${t("connector.remove_sign_in")} `}
            {t("connector.remove_why")}
          </p>
          {using.length > 0 && (
            <p className="careful">
              {t("connector.remove_scheduled", {
                names: using.map((one) => one.name).join(t("value.comma")),
              })}
            </p>
          )}
          <div className="buttons">
            <button type="button" className="button" onClick={() => setSure(false)}>
              {t("message.cancel")}
            </button>
            <button type="button" className="button main" onClick={remove} disabled={busy}>
              {t("settings.remove")}
            </button>
          </div>
        </div>
      </Sheet>
    </section>
  );
}

function NewToken({ connector, open, close }: { connector: Connector; open: boolean; close: () => void }) {
  const [token, setToken] = useState("");
  const [trouble, setTrouble] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await actions.changeConnector(connector.id, { token: token.trim() });
      setToken("");
      close();
      say(t("connector.token_changed"));
    } catch (error) {
      setTrouble(connectProblem(error instanceof Problem ? error.code : "unknown", connector.name));
    }
    setBusy(false);
  };
  return (
    <Sheet open={open} close={close} title={t("connector.new_token")}>
      <form
        className="form"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <Field
          name={t("connect.token")}
          value={token}
          change={(value) => {
            setToken(value);
            setTrouble("");
          }}
          secret
          first
        />
        {trouble && (
          <p className="refused" role="alert">
            {trouble}
          </p>
        )}
        <div className="buttons">
          <button type="submit" className="button main" disabled={!token.trim() || busy}>
            {t("connector.use_token")}
          </button>
        </div>
      </form>
    </Sheet>
  );
}
