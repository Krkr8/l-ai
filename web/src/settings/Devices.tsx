import {
  Check,
  ChevronRight,
  ExternalLink,
  Laptop,
  MonitorSmartphone,
  Plus,
  RotateCw,
  Smartphone,
} from "lucide-react";
import { lazy, type ReactNode, Suspense, useEffect, useRef, useState } from "react";
import { CopyText } from "../pieces/Copy";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { Problem } from "../state/api";
import { later } from "../state/later";
import { attempt, say } from "../state/page";
import { useKnown } from "../state/store";
import type { Device, Remote } from "../state/types";
import { problem, t, type Word, when } from "../words";

const Code = lazy(() => later(() => import("./Code")));
const ALLOW = "sudo tailscale set --operator=$USER";
const GET = "https://tailscale.com/download";
/** L-Ai's page for phones. What stands behind the # never leaves the phone. */
const PHONE = "https://krkr8.github.io/l-ai/#";

/** `kim-pc` for `kim-pc.tail0000.ts.net`, with or without `https://`. */
export const shortName = (address: string) => address.replace("https://", "").split(".")[0] ?? "";

/** L-Ai on the phone and the laptop, and this L-Ai as a window to another one. */
export function OtherDevices() {
  const here = useKnown((known) => known.here);
  const to = useKnown((known) => known.window.to);
  const name = useKnown((known) => known.remote.name || known.devices.name);
  const can = useKnown((known) => known.devices.can);
  return (
    <section id="devices">
      <h2>{t("devices.title")}</h2>
      {to ? (
        <AsWindow to={to} />
      ) : here && can ? (
        <Own />
      ) : here ? (
        <>
          <Opening />
          <ToOther />
        </>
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

// --- L-Ai's own way: the devices that were added, and adding another one

function Own() {
  const { all, relay } = useKnown((known) => known.devices);
  const tailscale = useRemote().state === "on";
  const [adding, setAdding] = useState(false);
  return (
    <>
      <p className="soft">{t("devices.own_why")}</p>
      {all.length > 0 && (
        <ul className="sources">
          {all.map((one) => (
            <Added key={one.id} one={one} />
          ))}
        </ul>
      )}
      <button type="button" className="button" onClick={() => setAdding(true)}>
        <Plus size={16} />
        {t("devices.add")}
      </button>
      <Sheet open={adding} close={() => setAdding(false)} title={t("devices.add")}>
        <Adding />
      </Sheet>
      <ToOther />
      <More name={t("devices.ways")} open={tailscale || relay !== ""}>
        <h3>Tailscale</h3>
        <Opening />
        <h3>{t("devices.relay")}</h3>
        <OwnRelay />
      </More>
    </>
  );
}

function Added({ one }: { one: Device }) {
  const phone = /iphone|ipad|android/i.test(one.name);
  return (
    <li>
      {phone ? <Smartphone size={19} /> : <Laptop size={19} />}
      <div className="two">
        <bdi className="one">{one.name}</bdi>
        <small>
          {one.here
            ? t(one.straight ? "devices.straight" : "devices.over_relay")
            : t("devices.last_here", { time: when(one.seen_at ?? one.added_at, true) })}
        </small>
      </div>
      <button
        type="button"
        className="button"
        onClick={async () => {
          if (await attempt(actions.removeDevice(one.id))) say(t("settings.removed", { name: one.name }));
        }}
      >
        {t("settings.remove")}
      </button>
    </li>
  );
}

/** Shows a code until a device has used it. */
function Adding() {
  const { all, awaiting } = useKnown((known) => known.devices);
  const [code, setCode] = useState("");
  const [trouble, setTrouble] = useState("");
  const before = useRef(all.map((one) => `${one.id} ${one.added_at}`));
  const added = all.find((one) => !before.current.includes(`${one.id} ${one.added_at}`));
  const make = async () => {
    setTrouble("");
    setCode("");
    try {
      setCode((await actions.deviceCode()).code);
    } catch (error) {
      setTrouble(problem(error instanceof Problem ? error.code : "unknown"));
    }
  };
  // biome-ignore lint/correctness/useExhaustiveDependencies: once, when it opens
  useEffect(() => {
    void make();
    return () => void actions.stopWaiting().catch(() => {});
  }, []);
  if (added)
    return (
      <p className="added" role="status">
        <Check size={20} />
        {t("devices.added", { name: added.name })}
      </p>
    );
  if (trouble || (code && !awaiting))
    return (
      <div className="form">
        <p role="alert">{trouble || t("devices.code_over")}</p>
        <div className="buttons">
          <button type="button" className="button main" onClick={() => void make()}>
            {t("devices.new_code")}
          </button>
        </div>
      </div>
    );
  return (
    <div className="adding">
      <div className="reach">
        <div className="code" data-waiting={!code || undefined}>
          {code ? (
            <Suspense>
              <Code text={PHONE + code} label={t("devices.code")} />
            </Suspense>
          ) : (
            <i className="busy" role="status" aria-label={t("devices.making_code")} />
          )}
        </div>
        <div>
          <h3>{t("devices.phone")}</h3>
          <ol>
            <li>{t("devices.phone_scan")}</li>
            <li>{t("devices.phone_keep")}</li>
            <li>{t("devices.phone_open")}</li>
          </ol>
        </div>
      </div>
      <h3>{t("devices.computer")}</h3>
      <p className="soft">{t("devices.computer_why", { other: t("devices.other") })}</p>
      <CopyText text={code}>{t("devices.copy_code")}</CopyText>
      <p className="soft">{t("devices.code_why")}</p>
    </div>
  );
}

function OwnRelay() {
  const relay = useKnown((known) => known.devices.relay);
  const [text, setText] = useState(relay);
  const [trouble, setTrouble] = useState("");
  return (
    <>
      <p className="soft">{t("devices.relay_why")}</p>
      <form
        className="by-address"
        onSubmit={async (event) => {
          event.preventDefault();
          try {
            await actions.changeRelay(text.trim());
            say(t("settings.saved"));
          } catch (error) {
            setTrouble(problem(error instanceof Problem ? error.code : "unknown"));
          }
        }}
      >
        <label className="line">
          <span>{t("devices.relay_address")}</span>
          <input
            className="input"
            value={text}
            onChange={(event) => {
              setText(event.target.value);
              setTrouble("");
            }}
            placeholder="https://relay.example.org"
            inputMode="url"
            autoCapitalize="none"
            autoComplete="off"
            spellCheck={false}
            dir="ltr"
          />
        </label>
        <button type="submit" className="button" disabled={text.trim() === relay}>
          {t("devices.relay_use")}
        </button>
      </form>
      {trouble && (
        <p className="refused" role="alert">
          {trouble}
        </p>
      )}
    </>
  );
}

// --- opening this L-Ai to the person's devices, through Tailscale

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
    </>
  );
}

/** The other way round: this computer shows the L-Ai of another one. */
function ToOther() {
  const [other, setOther] = useState(false);
  return (
    <>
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

/** Goes to the L-Ai on the person's other computer. */
export function OtherComputer() {
  const can = useKnown((known) => known.devices.can);
  if (!can) return <ThroughTailscale />;
  return (
    <div className="others">
      <GoThere
        label={t("devices.paste")}
        why={t("devices.paste_why")}
        hint="AQAx9f…"
        button={t("devices.connect")}
      />
      <More name={t("devices.tailscale_instead")}>
        <ThroughTailscale />
      </More>
    </div>
  );
}

const More = ({ name, open, children }: { name: string; open?: boolean; children: ReactNode }) => (
  <details className="other-ways" open={open}>
    <summary>
      <ChevronRight size={15} className="turns" />
      {name}
    </summary>
    <div>{children}</div>
  </details>
);

async function lookInto(to: string): Promise<string> {
  try {
    await actions.lookInto(to);
    location.reload();
    return "";
  } catch (error) {
    return problem(error instanceof Problem ? error.code : "unknown");
  }
}

type GoThereProps = { label: string; why?: string; hint: string; button: string };

/** With a code or an address of the other computer. */
function GoThere({ label, why, hint, button }: GoThereProps) {
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [trouble, setTrouble] = useState("");
  return (
    <>
      {why && <p className="soft where-code">{why}</p>}
      <form
        className="by-address"
        onSubmit={async (event) => {
          event.preventDefault();
          if (busy || !to.trim()) return;
          setBusy(true);
          const found = await lookInto(to.trim());
          setTrouble(found);
          if (found) setBusy(false);
        }}
      >
        <label className="line">
          <span>{label}</span>
          <input
            className="input"
            value={to}
            onChange={(event) => {
              setTo(event.target.value);
              setTrouble("");
            }}
            placeholder={hint}
            inputMode="url"
            autoCapitalize="none"
            autoComplete="off"
            spellCheck={false}
            dir="ltr"
          />
        </label>
        <button type="submit" className="button" disabled={busy || !to.trim()}>
          {busy ? <i className="busy" /> : <MonitorSmartphone size={16} />}
          {button}
        </button>
      </form>
      {trouble && (
        <p className="refused" role="alert">
          {trouble}
        </p>
      )}
    </>
  );
}

/** Finds it by itself, when both are in the person's Tailscale network. */
function ThroughTailscale() {
  const remote = useRemote();
  const joined = JOINED.includes(remote.state);
  const [found, setFound] = useState<actions.Reachable[]>();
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
    setTrouble(await lookInto(to));
    setBusy(false);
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
      {trouble && (
        <p className="refused" role="alert">
          {trouble}
        </p>
      )}
      <GoThere
        label={t("devices.by_address")}
        hint="computer.tail1234.ts.net"
        button={t("devices.open_it")}
      />
    </div>
  );
}
