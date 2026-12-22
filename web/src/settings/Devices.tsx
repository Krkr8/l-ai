import { Check, ExternalLink, Laptop, MonitorSmartphone, RotateCw } from "lucide-react";
import { lazy, type ReactNode, Suspense, useEffect, useState } from "react";
import { CopyText } from "../pieces/Copy";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { Problem } from "../state/api";
import { later } from "../state/later";
import { attempt } from "../state/page";
import { useKnown } from "../state/store";
import type { Remote } from "../state/types";
import { problem, t, type Word } from "../words";

const Code = lazy(() => later(() => import("./Code")));
const ALLOW = "sudo tailscale set --operator=$USER";
const GET = "https://tailscale.com/download";

/** `kim-pc` for `kim-pc.tail0000.ts.net`, with or without `https://`. */
export const shortName = (address: string) => address.replace("https://", "").split(".")[0] ?? "";

/** L-Ai on the phone and the laptop, and this L-Ai as a window to another one. */
export function OtherDevices() {
  const here = useKnown((known) => known.here);
  const to = useKnown((known) => known.window.to);
  const name = useKnown((known) => known.remote.name);
  return (
    <section id="devices">
      <h2>{t("devices.title")}</h2>
      {to ? (
        <AsWindow to={to} />
      ) : here ? (
        <Opening />
      ) : (
        <p className="soft">{t("devices.from_afar", { name: shortName(name) })}</p>
      )}
    </section>
  );
}

function AsWindow({ to }: { to: string }) {
  const [busy, setBusy] = useState(false);
  const back = async () => {
    setBusy(true);
    if (await attempt(actions.lookInto(null))) location.reload();
    setBusy(false);
  };
  return (
    <>
      <p className="soft">{t("devices.window", { name: shortName(to) })}</p>
      <div className="buttons">
        <button type="button" className="button" onClick={back} disabled={busy}>
          {t("devices.own_again")}
        </button>
      </div>
    </>
  );
}

// --- opening this L-Ai to the person's devices

const JOINED = ["off", "on"];

/** Asks how Tailscale stands now, and the engine keeps looking for a while. */
function useRemote(): Remote {
  useEffect(() => {
    void actions.remote("look").catch(() => {});
  }, []);
  return useKnown((known) => known.remote);
}

function Opening() {
  const remote = useRemote();
  const [other, setOther] = useState(false);
  const { state, busy } = remote;
  return (
    <>
      <p className="soft">{t("devices.why")}</p>
      {state === "on" && busy !== "certificate" ? (
        <Open remote={remote} />
      ) : (
        <ol className="way">
          <Joining remote={remote} />
          <Step
            number={3}
            title={t("devices.open")}
            now={state === "off" || busy === "certificate"}
            remote={remote}
            does={["on", "certificate"]}
          >
            <p>{t("devices.open_why", { owner: remote.owner })}</p>
            <p className="soft">{t("devices.public_name", { name: remote.name })}</p>
            <Go what="on" remote={remote}>
              {t("devices.turn_on")}
            </Go>
          </Step>
        </ol>
      )}
      <p className="soft instead">
        <button type="button" className="link" onClick={() => setOther(true)}>
          {t("devices.other")}
        </button>
      </p>
      <Sheet open={other} close={() => setOther(false)} title={t("devices.other")}>
        <div className="form">
          <p className="soft">{t("devices.other_why")}</p>
          <OtherComputer />
        </div>
      </Sheet>
    </>
  );
}

/** The two steps that every computer needs: to have Tailscale, and to be signed in there. */
function Joining({ remote }: { remote: Remote }) {
  const { state, owner } = remote;
  const joined = JOINED.includes(state);
  return (
    <>
      <Step
        number={1}
        title={t("devices.get")}
        now={state === "missing"}
        done={state !== "missing" && state !== "unknown"}
      >
        <p>{t("devices.get_why")}</p>
        <a className="button main" href={GET} target="_blank" rel="noreferrer">
          <ExternalLink size={16} />
          {t("devices.get_it")}
        </a>
      </Step>
      <Step
        number={2}
        title={joined ? t("devices.signed_in", { owner }) : t("devices.sign_in")}
        now={!joined && state !== "missing" && state !== "unknown"}
        done={joined}
        remote={remote}
        does={["sign_in", "connect"]}
      >
        {state === "signed_out" && (
          <>
            <p>{t("devices.sign_in_why")}</p>
            <Go what="sign_in" remote={remote}>
              {t("devices.sign_in")}
            </Go>
          </>
        )}
        {state === "stopped" && (
          <>
            <p>{t("devices.stopped")}</p>
            <Go what="connect" remote={remote}>
              {t("devices.connect")}
            </Go>
          </>
        )}
        {state === "tagged" && <p>{t("devices.tagged")}</p>}
        {state === "not_approved" && (
          <There say="devices.not_approved" to="https://login.tailscale.com/admin/machines" />
        )}
        {state === "no_names" && <There say="devices.no_names" to="https://login.tailscale.com/admin/dns" />}
      </Step>
    </>
  );
}

const There = ({ say, to }: { say: Word; to: string }) => (
  <>
    <p>{t(say)}</p>
    <a className="button" href={to} target="_blank" rel="noreferrer">
      <ExternalLink size={16} />
      {t("devices.tailscale_page")}
    </a>
  </>
);

type StepProps = {
  number: number;
  title: string;
  now: boolean;
  done?: boolean;
  /** Given when this step is something that can be under way or go wrong. */
  remote?: Remote;
  does?: Remote["busy"][];
  children: ReactNode;
};

/** One step of the way. Only the one whose turn it is shows more than its name. */
const Step = ({ number, title, now, done, remote, does, children }: StepProps) => (
  <li data-now={now || undefined} data-done={done || undefined} aria-current={now ? "step" : undefined}>
    <i aria-hidden="true">{done ? <Check size={15} /> : number}</i>
    <div>
      <h3>
        {title}
        {done && <span className="hidden"> {t("devices.done")}</span>}
      </h3>
      {now && (
        <div className="more">
          {remote?.busy && does?.includes(remote.busy) ? <Underway remote={remote} /> : children}
          {remote && !remote.busy && <Trouble remote={remote} />}
        </div>
      )}
    </div>
  </li>
);

function Go({
  what,
  remote,
  children,
}: {
  what: "sign_in" | "connect" | "on";
  remote: Remote;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      className="button main"
      disabled={remote.busy !== ""}
      onClick={() => attempt(actions.remote(what))}
    >
      {remote.problem ? t("add.again") : children}
    </button>
  );
}

const Underway = ({ remote }: { remote: Remote }) => (
  <div role="status">
    <p className="waiting">
      <i className="busy" />
      {t(
        remote.page
          ? "devices.waiting"
          : remote.busy === "certificate"
            ? "devices.certificate"
            : "devices.asking",
      )}
    </p>
    {remote.page && (
      <p className="soft">
        {t("devices.page_again")}{" "}
        <a href={remote.page} target="_blank" rel="noreferrer" dir="ltr">
          {remote.page}
        </a>
      </p>
    )}
  </div>
);

function Trouble({ remote }: { remote: Remote }) {
  if (!remote.problem) return null;
  const { code, detail } = remote.problem;
  const linux = !/Windows/.test(navigator.userAgent);
  const words: Record<string, Word> = {
    no_answer: "devices.no_answer",
    not_allowed: linux ? "devices.not_allowed_linux" : "devices.not_allowed",
    too_long: "devices.too_long",
    no_port: "devices.no_port",
  };
  return (
    <div className="refused" role="alert">
      <p>{t(words[code] ?? (detail ? "devices.failed_with" : "devices.failed"), { detail })}</p>
      {code === "not_allowed" && linux && <Command text={ALLOW} label={t("desktop.copy_command")} />}
    </div>
  );
}

const Command = ({ text, label }: { text: string; label: string }) => (
  <div className="command">
    <code dir="ltr">{text}</code>
    <CopyText text={text}>{label}</CopyText>
  </div>
);

/** It is on: the address, and how to get there with the phone. */
function Open({ remote }: { remote: Remote }) {
  const { address, owner, devices } = remote;
  const [busy, setBusy] = useState(false);
  return (
    <>
      <div className="reach">
        <div className="code">
          <Suspense>
            <Code text={address} label={t("devices.code")} />
          </Suspense>
        </div>
        <div>
          <h3>{t("devices.phone")}</h3>
          <ol>
            <li>{t("devices.phone_join", { owner })}</li>
            <li>{t("devices.phone_scan")}</li>
            <li>{t("devices.phone_keep")}</li>
          </ol>
        </div>
      </div>
      <Command text={address} label={t("devices.copy")} />
      <p className="soft">
        {t("devices.only_you", { owner })}
        {devices.length > 0 && ` ${t("devices.list", { devices: devices.join(", ") })}`}
      </p>
      <div className="buttons">
        <button
          type="button"
          className="button"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            await attempt(actions.remote("off"));
            setBusy(false);
          }}
        >
          {t("devices.turn_off")}
        </button>
      </div>
    </>
  );
}

// --- this L-Ai as a window to another one

/** Finds the L-Ai on the person's other computer and goes there. */
export function OtherComputer() {
  const remote = useRemote();
  const joined = JOINED.includes(remote.state);
  const [found, setFound] = useState<actions.Reachable[]>();
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState("");
  const look = () => {
    setFound(undefined);
    actions.otherComputers().then(
      (answer) => setFound(answer.found),
      () => setFound([]),
    );
  };
  // biome-ignore lint/correctness/useExhaustiveDependencies: once, as soon as there is a network to look in
  useEffect(() => {
    if (joined) look();
  }, [joined]);
  const open = async (to: string) => {
    setBusy(true);
    setTrouble("");
    try {
      await actions.lookInto(to);
      location.reload();
    } catch (error) {
      setTrouble(problem(error instanceof Problem ? error.code : "unknown"));
      setBusy(false);
    }
  };
  if (!joined)
    return (
      <ol className="way">
        <Joining remote={remote} />
      </ol>
    );
  return (
    <div className="others">
      {!found ? (
        <p className="waiting" role="status">
          <i className="busy" />
          {t("devices.searching")}
        </p>
      ) : (
        <>
          {found.length ? (
            <ul className="rows">
              {found.map((one) => (
                <li key={one.address}>
                  <button type="button" onClick={() => open(one.address)} disabled={busy}>
                    <Laptop size={19} />
                    <span className="two">
                      <bdi className="one">{one.name}</bdi>
                      <small dir="ltr">{one.address.replace("https://", "")}</small>
                    </span>
                    <span className="there">{t("devices.use_it")}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p>{t("devices.none_found")}</p>
          )}
          <button type="button" className="link again" onClick={look}>
            <RotateCw size={15} />
            {t("devices.search_again")}
          </button>
        </>
      )}
      <form
        className="by-address"
        onSubmit={(event) => {
          event.preventDefault();
          if (!busy && address.trim()) void open(address.trim());
        }}
      >
        <label className="line">
          <span>{t("devices.by_address")}</span>
          <input
            className="input"
            value={address}
            onChange={(event) => {
              setAddress(event.target.value);
              setTrouble("");
            }}
            placeholder="computer.tail1234.ts.net"
            inputMode="url"
            autoCapitalize="none"
            autoComplete="off"
            spellCheck={false}
            dir="ltr"
          />
        </label>
        <button type="submit" className="button" disabled={busy || !address.trim()}>
          <MonitorSmartphone size={16} />
          {t("devices.open_it")}
        </button>
      </form>
      {trouble && (
        <p className="refused" role="alert">
          {trouble}
        </p>
      )}
    </div>
  );
}
