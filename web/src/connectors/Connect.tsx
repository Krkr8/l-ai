import { ChevronRight, Globe, Link as LinkIcon } from "lucide-react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { Toggle } from "../models/Picker";
import { CopyText } from "../pieces/Copy";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { Problem } from "../state/api";
import { connecting, say } from "../state/page";
import { useKnown } from "../state/store";
import type { Connector } from "../state/types";
import { problem, t, type Word } from "../words";
import { type Choice, Tools } from "./Tools";

/** Where a search of the web is free and needs no account. Nothing is sent there until somebody adds it. */
export const EXA = { address: "https://mcp.exa.ai/mcp", host: "mcp.exa.ai" };
/** Where a server has to send people back to, when its client was made by hand. */
const CALLBACK = "http://127.0.0.1:8750/callback";

/**
 * The window for adding a connector, signing in to it, and looking through its tools. Which of these it shows follows
 * from how the connector stands, so it goes on by itself when the browser comes back.
 */
export function Connect() {
  const now = connecting.use();
  const [shown, setShown] = useState(now);
  if (now !== null && now !== shown) setShown(now);
  const found = useKnown((known) => known.connectors.find((one) => one.id === shown?.id));
  const close = () => connecting.set(null);
  return (
    <Sheet open={now !== null} close={close} title={found ? found.name : t("connect.title")}>
      {found ? (
        found.state === "sign_in" ? (
          <SignIn key={found.id} connector={found} atOnce={shown?.at_once} />
        ) : found.state === "unseen" ? (
          <Agree key={found.id} connector={found} close={close} />
        ) : (
          <Ready connector={found} close={close} />
        )
      ) : (
        <Address
          first={{ address: shown?.address ?? "", name: shown?.name ?? "" }}
          done={(id) => connecting.set({ id })}
        />
      )}
    </Sheet>
  );
}

/** The words for what went wrong with the address, the sign-in or the server behind it. */
export function connectProblem(code: string, name = ""): string {
  const words: Record<string, Word> = {
    unreachable: "connect.unreachable",
    not_there: "connect.not_there",
    slow: "connect.slow",
    broken: "connect.broken",
    no_address: "connect.no_address",
    not_safe: "connect.not_safe",
    name_taken: "connect.name_taken",
    missing_name: "connect.missing_name",
    missing_address: "connect.missing_address",
    wrong_token: "connect.wrong_token",
    declined: "connect.declined",
    too_late: "connect.too_late",
    port_taken: "connect.port_taken",
    sign_in_away: "connect.sign_in_away",
    no_sign_in: "connect.no_sign_in",
    sign_in_ended: "connector.why_sign_in_ended",
    more_access: "connector.why_more_access",
    no_tools: "connector.no_tools",
    sign_in: "connector.why_sign_in",
    too_long: "problem.not_understood",
  };
  const word = words[code];
  return word ? t(word, { name: name || t("connect.it") }) : problem(code);
}

const codeOf = (error: unknown) => (error instanceof Problem ? error.code : "unknown");

function Refused({ code, name, children }: { code: string; name?: string; children?: ReactNode }) {
  if (!code) return null;
  return (
    <div className="refused" role="alert">
      <p>{connectProblem(code, name)}</p>
      {children}
    </div>
  );
}

/** Without a keyring, the person decides whether a secret may lie in a file. */
function NoKeyring({ again }: { again: () => void }) {
  return (
    <div className="form">
      <p>{t("connect.no_keyring")}</p>
      <div className="buttons">
        <button
          type="button"
          className="button main"
          onClick={async () => {
            await actions.changeSettings({ keys_in_file: true }).catch(() => {});
            again();
          }}
        >
          {t("add.use_file")}
        </button>
      </div>
    </div>
  );
}

type FieldProps = {
  name: string;
  value: string;
  change: (value: string) => void;
  secret?: boolean;
  hint?: string;
  first?: boolean;
  own?: boolean; // written in the person's own language
  most?: number;
};
export const Field = ({ name, value, change, secret, hint, first, own, most }: FieldProps) => (
  <label className="line">
    <span>{name}</span>
    <input
      className="input"
      type={secret ? "password" : "text"}
      value={value}
      onChange={(event) => change(event.target.value)}
      placeholder={hint}
      maxLength={most}
      autoComplete="off"
      spellCheck={false}
      dir={own ? "auto" : "ltr"}
      // biome-ignore lint/a11y/noAutofocus: the window was opened to fill this in
      autoFocus={first}
    />
  </label>
);

// --- 1. where it is

type AddressProps = { first: { address: string; name: string }; done: (id: string) => void };

function Address({ first, done }: AddressProps) {
  const connectors = useKnown((known) => known.connectors);
  const [address, setAddress] = useState(first.address);
  const [name, setName] = useState(first.name);
  const [client, setClient] = useState("");
  const [secret, setSecret] = useState("");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState("");
  const exa = address.includes(EXA.host);
  const offered = !exa && !connectors.some((one) => one.address.includes(EXA.host));
  const form = useRef<HTMLFormElement>(null);
  const connect = async () => {
    const missing = address.trim() ? (name.trim() ? "" : "name") : "address";
    if (missing) {
      setTrouble(`missing_${missing}`);
      form.current?.querySelectorAll<HTMLInputElement>("input")[missing === "name" ? 1 : 0]?.focus();
      return;
    }
    setBusy(true);
    setTrouble("");
    try {
      const found = await actions.addConnector({
        address: address.trim(),
        name: name.trim(),
        ...(client.trim() ? { client_id: client.trim() } : {}),
        ...(secret.trim() ? { secret: secret.trim() } : {}),
        ...(token.trim() ? { token: token.trim() } : {}),
      });
      if (exa) await actions.changeConnector(found.id, { only_asked: true });
      done(found.id);
    } catch (error) {
      setTrouble(codeOf(error));
      setBusy(false);
    }
  };
  if (trouble === "no_keyring") return <NoKeyring again={connect} />;
  return (
    <form
      className="form"
      ref={form}
      onSubmit={(event) => {
        event.preventDefault();
        if (!busy) void connect();
      }}
    >
      <p className="soft">{t("connect.why")}</p>
      <Field
        name={t("connect.address")}
        value={address}
        change={(value) => {
          setAddress(value);
          setTrouble("");
        }}
        hint="https://example.org/mcp"
        first
      />
      <Field
        name={t("connect.name")}
        value={name}
        change={(value) => {
          setName(value);
          setTrouble("");
        }}
        hint={t("connect.name_hint")}
        own
        most={40}
      />
      {exa && <p className="soft">{t("connect.exa_note")}</p>}
      <details className="advanced">
        <summary>
          <ChevronRight size={15} className="turns" />
          {t("connect.advanced")}
        </summary>
        <p className="soft">{t("connect.advanced_why")}</p>
        <Field name={t("connect.client")} value={client} change={setClient} />
        {client && <BackTo />}
        {client && <Field name={t("connect.secret")} value={secret} change={setSecret} secret />}
        <Field name={t("connect.token")} value={token} change={setToken} secret />
      </details>
      <Refused code={trouble} />
      <div className="buttons">
        <button type="submit" className="button main" disabled={busy}>
          {t(busy ? "connect.asking" : "add.connect")}
        </button>
      </div>
      {offered && (
        <>
          <h3>{t("connect.suggested")}</h3>
          <ul className="rows">
            <li>
              <button
                type="button"
                onClick={() => {
                  setAddress(EXA.address);
                  setName(t("connect.exa_name"));
                }}
              >
                <Globe size={18} />
                <span className="two">
                  {t("connect.exa")}
                  <small>{t("connect.exa_why")}</small>
                </span>
                <ChevronRight size={16} className="turns" />
              </button>
            </li>
          </ul>
        </>
      )}
    </form>
  );
}

const BackTo = () => (
  <p className="soft">
    {t("connect.callback")}{" "}
    <code dir="ltr" className="select-all">
      {CALLBACK}
    </code>
  </p>
);

// --- 2. signing in

function SignIn({ connector, atOnce }: { connector: Connector; atOnce: boolean | undefined }) {
  const { id, name } = connector;
  const [address, setAddress] = useState("");
  const [trouble, setTrouble] = useState("");
  const [busy, setBusy] = useState(false);
  const [asks, setAsks] = useState(false); // for a client id
  const [client, setClient] = useState("");
  const [secret, setSecret] = useState("");
  const begin = async () => {
    setBusy(true);
    setTrouble("");
    try {
      const wanted = client.trim()
        ? { client_id: client.trim(), ...(secret.trim() ? { secret: secret.trim() } : {}) }
        : undefined;
      setAddress((await actions.signIn(id, wanted)).address);
      setAsks(false);
    } catch (error) {
      const code = codeOf(error);
      if (code === "needs_client_id") setAsks(true);
      else setTrouble(code);
    }
    setBusy(false);
  };
  const begun = useRef(false);
  // biome-ignore lint/correctness/useExhaustiveDependencies: only once, at the beginning
  useEffect(() => {
    if (atOnce && !begun.current) void begin();
    begun.current = true;
  }, []);
  if (trouble === "no_keyring") return <NoKeyring again={begin} />;
  if (address)
    return (
      <div className="form" role="status">
        <p className="waiting">
          <i className="busy" />
          {t("connect.waiting", { name })}
        </p>
        <p className="soft">{t("connect.waiting_why")}</p>
        <div className="buttons">
          <CopyText text={address}>
            <LinkIcon size={16} />
            {t("connect.copy_link")}
          </CopyText>
          <button type="button" className="button" onClick={begin} disabled={busy}>
            {t("connect.again")}
          </button>
        </div>
      </div>
    );
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault();
        if (!busy) void begin();
      }}
    >
      {asks ? (
        <>
          <p>{t("connect.needs_client", { name })}</p>
          <Field name={t("connect.client")} value={client} change={setClient} first />
          <Field name={t("connect.secret")} value={secret} change={setSecret} secret />
          <BackTo />
        </>
      ) : (
        <p>{t("connect.sign_in_why", { name })}</p>
      )}
      <Refused code={trouble} name={name} />
      <div className="buttons">
        <button type="submit" className="button main" disabled={busy || (asks && !client.trim())}>
          {t("connector.sign_in")}
        </button>
      </div>
    </form>
  );
}

// --- 3. what it may do

/** Tools that the person hasn't agreed to yet. */
function Agree({ connector, close }: { connector: Connector; close: () => void }) {
  const { id, name, unseen } = connector;
  const [found, setFound] = useState<actions.FullConnector>();
  const [choice, setChoice] = useState<Record<string, Choice>>({});
  const [alone, setAlone] = useState(connector.local_only);
  const [trouble, setTrouble] = useState("");
  const [busy, setBusy] = useState(false);
  const base = useId();
  const first = useRef(!connector.confirmed).current;
  const asked = useRef(false);
  const [asking, setAsking] = useState(false);
  // biome-ignore lint/correctness/useExhaustiveDependencies: the tools can change while somebody looks at them
  useEffect(() => {
    let left = false;
    const get = async () => {
      let now = await actions.connector(id);
      if (!now.tools.length && !asked.current) {
        // After a restore nobody has asked it yet. If it can't be reached, this window shows that by itself.
        asked.current = true;
        setAsking(true);
        await actions.lookAtConnector(id);
        now = await actions.connector(id);
      }
      if (!left) setFound(now);
    };
    get().catch((error) => !left && setTrouble(codeOf(error)));
    return () => {
      left = true;
    };
  }, [id, unseen]);
  const tools = (found?.tools ?? [])
    .filter((one) => one.state !== "ok")
    .map((one) => ({ ...one, ...choice[one.name] }));
  const agree = async () => {
    setBusy(true);
    try {
      const wanted = Object.fromEntries(
        tools.map(({ name, print, changes, on }) => [name, { print, changes, on }]),
      );
      await actions.agreeToTools(id, wanted, first ? alone : undefined);
      close();
      say(t(first ? "connect.ready" : "connect.agreed", { name }));
    } catch (error) {
      setTrouble(codeOf(error));
    }
    setBusy(false);
  };
  const again = async () => {
    setBusy(true);
    setTrouble("");
    try {
      await actions.lookAtConnector(id);
      setFound(await actions.connector(id));
    } catch (error) {
      setTrouble(codeOf(error));
    }
    setBusy(false);
  };
  if (!found)
    return (
      <div className="form agree-empty">
        <Refused code={trouble} name={name} />
        {asking && !trouble && (
          <p className="waiting" role="status">
            <i className="busy" />
            {t("connector.asking_tools", { name })}
          </p>
        )}
      </div>
    );
  return (
    <div className="agree">
      <p>{t(first ? "connect.look" : "connect.look_again", { name })}</p>
      {first && (
        <div className="setting boxed">
          <label htmlFor={base}>
            {t("connector.local_only")}
            <small>{t(connector.mail ? "connector.local_only_mail" : "connector.local_only_why")}</small>
          </label>
          <Toggle id={base} on={alone} change={setAlone} />
        </div>
      )}
      <Tools tools={tools} change={(tool, to) => setChoice((before) => ({ ...before, [tool.name]: to }))} />
      {!tools.length && <p className="soft">{t("connector.no_tools")}</p>}
      <Refused code={trouble} name={name} />
      <div className="buttons end">
        {tools.length ? (
          <button type="button" className="button main" onClick={agree} disabled={busy}>
            {t("connect.use")}
          </button>
        ) : (
          <button type="button" className="button" onClick={again} disabled={busy}>
            {t("add.again")}
          </button>
        )}
      </div>
    </div>
  );
}

/** There is nothing left to do here: it works, or it can't be reached. */
function Ready({ connector, close }: { connector: Connector; close: () => void }) {
  const [busy, setBusy] = useState(false);
  const good = connector.state === "ready";
  useEffect(() => {
    // Signed in again, with nothing new to look at.
    if (!good || connecting.get()?.id !== connector.id) return;
    close();
    say(t("connect.ready", { name: connector.name }));
  }, [good, connector.id, connector.name, close]);
  if (good) return null;
  return (
    <div className="form">
      <Refused code={connector.problem ?? "unknown"} name={connector.name} />
      <div className="buttons">
        <button
          type="button"
          className="button"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            await actions.lookAtConnector(connector.id).catch(() => {});
            setBusy(false);
          }}
        >
          {t("add.again")}
        </button>
      </div>
    </div>
  );
}
