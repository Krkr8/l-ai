import { Check, ChevronRight, Cloud, FileBox, Link2, Search, Terminal } from "lucide-react";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { Problem } from "../state/api";
import { adding, say } from "../state/page";
import { useKnown } from "../state/store";
import type { Computer, Model, Place, Source } from "../state/types";
import { problem, size, t, type Word } from "../words";
import { Files } from "./Files";
import { OfferCard } from "./Offer";

const PROGRAMS = ["ollama", "lmstudio"];
const PAGES: Record<string, string> = {
  ollama: "https://ollama.com/download",
  lmstudio: "https://lmstudio.ai/download",
};

/** What this computer can do. It is looked at again whenever somebody asks. */
export function useComputer(now = true): Computer | undefined {
  const [found, setFound] = useState<Computer>();
  const folder = useKnown((known) => known.settings.models_folder);
  // biome-ignore lint/correctness/useExhaustiveDependencies: another folder can have more room
  useEffect(() => {
    if (now) actions.computer().then(setFound, () => {});
  }, [now, folder]);
  return found;
}

let fresh = false; // a model was just added

/** Closes the window after a model was added. A question may wait in the box, so the cursor goes there. */
function done(name: string) {
  fresh = true;
  adding.set(null);
  say(t("add.done", { name }));
}

function toTheBox(): boolean {
  const added = fresh;
  fresh = false;
  if (!added || !document.querySelector(".box textarea")) return false;
  dispatchEvent(new Event("write-now"));
  return true;
}

/** The window for adding models. [adding] says which way was chosen. */
export function Add() {
  const way = adding.use();
  const places = useKnown((known) => known.places);
  // While the window closes, it keeps showing what it showed.
  const [shown, setShown] = useState(way);
  if (way !== null && way !== shown) setShown(way);
  const place = places.find((one) => one.kind === shown);
  const title =
    shown === "file"
      ? t("add.file")
      : shown === "address"
        ? t("add.address")
        : (place?.name ?? t("add.title"));
  return (
    <Sheet
      open={way !== null}
      close={() => adding.set(null)}
      title={title}
      closed={toTheBox}
      back={shown !== "choose" ? () => adding.set("choose") : undefined}
    >
      {shown === "choose" && <Ways offers />}
      {shown === "file" && <AddFile />}
      {place && <Connect key={place.kind} place={place} />}
    </Sheet>
  );
}

// --- which way

export function Ways({ offers = false }: { offers?: boolean }) {
  const places = useKnown((known) => known.places);
  const sources = useKnown((known) => known.sources);
  const computer = useComputer();
  const there = (kind: string) => sources.some((one) => one.kind === kind);
  const programs = places.filter((one) => PROGRAMS.includes(one.kind));
  const clouds = places.filter((one) => one.needs_key);
  return (
    <div className="ways">
      <h3>{t("add.here")}</h3>
      {offers &&
        computer?.offers
          .filter((one) => one.fits !== "no")
          .map((one) => <OfferCard key={one.id} offer={one} computer={computer} />)}
      <ul className="rows">
        <Way kind="file" icon={<FileBox size={18} />} name={t("add.file")} why={t("add.file_why")} />
        {programs.map((one) => (
          <Way
            key={one.kind}
            kind={one.kind}
            icon={<Terminal size={18} />}
            name={one.name}
            why={t(one.kind === "ollama" ? "add.ollama_why" : "add.lmstudio_why")}
            note={there(one.kind) ? "added" : computer?.running.includes(one.kind) ? "running" : undefined}
          />
        ))}
        <Way kind="address" icon={<Link2 size={18} />} name={t("add.address")} why={t("add.address_why")} />
      </ul>
      <h3>{t("add.cloud")}</h3>
      <p className="soft">{t("add.cloud_why")}</p>
      <ul className="rows">
        {clouds.map((one) => (
          <Way
            key={one.kind}
            kind={one.kind}
            icon={<Cloud size={18} className="away" />}
            name={one.name}
            why={t("add.key_why")}
            note={there(one.kind) ? "added" : undefined}
          />
        ))}
      </ul>
    </div>
  );
}

type WayProps = {
  kind: string;
  icon: ReactNode;
  name: string;
  why: string;
  note?: "added" | "running" | undefined;
};
const Way = ({ kind, icon, name, why, note }: WayProps) => (
  <li>
    <button type="button" onClick={() => adding.set(kind)}>
      {icon}
      <span className="two">
        {name}
        <small>{why}</small>
      </span>
      {note && (
        <span className="there">
          {note === "added" && <Check size={15} />}
          {t(`add.${note}`)}
        </span>
      )}
      <ChevronRight size={16} className="turns" />
    </button>
  </li>
);

// --- a file

function AddFile() {
  const [trouble, setTrouble] = useState("");
  const pick = async (path: string) => {
    try {
      const { model } = await actions.addFile(path);
      done(path.split(/[\\/]/).at(-1) ?? model);
    } catch (error) {
      setTrouble(problem(error instanceof Problem ? error.code : "unknown"));
    }
  };
  return (
    <>
      {trouble && (
        <p className="refused" role="alert">
          {trouble}
        </p>
      )}
      <Files want="file" pick={pick} />
    </>
  );
}

// --- a program or a cloud

/** The computer that an address leads to, when it is another one. */
export function otherComputer(address: string): string | null {
  const text = address.trim();
  if (!text) return null;
  try {
    const { hostname } = new URL(/^[a-z]+:\/\//i.test(text) ? text : `http://${text}`);
    return /^(localhost|127(\.\d+){3}|\[::1\]|.*\.localhost)$/.test(hostname) || !/[.:\]]/.test(hostname)
      ? null
      : hostname;
  } catch {
    return null; // not finished yet
  }
}

type Doing = { state: "asking" | "busy" } | { state: "trouble"; code: string; detail?: string };

function Connect({ place }: { place: Place }) {
  const program = PROGRAMS.includes(place.kind);
  const cloud = place.needs_key;
  const [address, setAddress] = useState("");
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  const [doing, setDoing] = useState<Doing>({ state: program ? "busy" : "asking" });
  const [added, setAdded] = useState<{ source: Source; available: Model[] }>();
  const [missing, setMissing] = useState<Word>();
  const [locked, setLocked] = useState(false); // a program that turned out to want a key
  const form = useRef<HTMLFormElement>(null);

  const start = () => {
    const lacks =
      place.kind === "address" && !address.trim()
        ? "connect.missing_address"
        : (cloud || locked) && !key.trim()
          ? "add.missing_key"
          : undefined;
    setMissing(lacks);
    if (lacks) form.current?.querySelector("input")?.focus();
    else void connect();
  };
  const connect = async () => {
    setDoing({ state: "busy" });
    try {
      const found = await actions.connect({
        kind: place.kind,
        ...(key.trim() ? { key: key.trim() } : {}),
        ...(place.kind === "address" ? { address, ...(name.trim() ? { name: name.trim() } : {}) } : {}),
      });
      if (found.source.models.length < found.available.length) return setAdded(found);
      done(found.source.name);
    } catch (error) {
      const code = error instanceof Problem ? error.code : "unknown";
      const detail = error instanceof Problem ? error.facts?.detail : undefined;
      if (program && code === "wrong_key") setLocked(true);
      // Nobody has typed a key yet, so none of them is wrong.
      if (program && code === "wrong_key" && !key.trim()) return setDoing({ state: "asking" });
      setDoing({ state: "trouble", code, ...(detail ? { detail } : {}) });
    }
  };
  // Nothing has to be asked for a program on this computer.
  // biome-ignore lint/correctness/useExhaustiveDependencies: only once, at the beginning
  useEffect(() => {
    if (program) void connect();
  }, []);

  if (added)
    return <Choose source={added.source} models={added.available} done={() => done(added.source.name)} />;
  const busy = doing.state === "busy";
  const goesTo = place.kind === "address" ? otherComputer(address) : null;
  if (doing.state === "trouble" && doing.code === "no_keyring")
    return (
      <div className="form">
        <p>{t("add.no_keyring")}</p>
        <div className="buttons">
          <button
            type="button"
            className="button main"
            onClick={async () => {
              await actions.changeSettings({ keys_in_file: true }).catch(() => {});
              await connect();
            }}
          >
            {t("add.use_file")}
          </button>
        </div>
      </div>
    );
  return (
    <form
      className="form"
      ref={form}
      onChange={() => setMissing(undefined)}
      onSubmit={(event) => {
        event.preventDefault();
        if (!busy) start();
      }}
    >
      {cloud && <p className="soft">{t("add.cloud_why")}</p>}
      {place.kind === "address" && (
        <label className="line">
          <span>{t("add.address_field")}</span>
          <input
            className="input"
            value={address}
            onChange={(event) => setAddress(event.target.value)}
            placeholder="http://localhost:8080/v1"
            inputMode="url"
            autoComplete="off"
            spellCheck={false}
            dir="ltr"
            // biome-ignore lint/a11y/noAutofocus: the window was opened to fill this in
            autoFocus
          />
          {goesTo && (
            <small className="goes">
              <Cloud size={14} className="away" />
              {t("add.address_leaves", { name: goesTo })}
            </small>
          )}
        </label>
      )}
      {locked && <p className="soft">{t("add.locked_program", { name: place.name })}</p>}
      {(!program || locked) && (
        <label className="line">
          <span>{t(cloud || locked ? "add.key" : "add.key_optional")}</span>
          <input
            className="input"
            type="password"
            value={key}
            onChange={(event) => setKey(event.target.value)}
            autoComplete="off"
            spellCheck={false}
            dir="ltr"
            // biome-ignore lint/a11y/noAutofocus: the window was opened to fill this in
            autoFocus={cloud || locked}
          />
        </label>
      )}
      {cloud && (
        <p className="soft">
          <a href={place.keys} target="_blank" rel="noreferrer">
            {t("add.get_key", { name: place.name })}
          </a>
          . {t("add.key_kept")}
        </p>
      )}
      {place.kind === "address" && (
        <label className="line">
          <span>{t("add.name_field")}</span>
          <input
            className="input"
            value={name}
            maxLength={60}
            onChange={(event) => setName(event.target.value)}
            autoComplete="off"
            dir="auto"
          />
        </label>
      )}
      {program && busy && <p className="soft">{t("add.looking_for", { name: place.name })}</p>}
      {missing ? (
        <p className="refused" role="alert">
          {t(missing)}
        </p>
      ) : (
        doing.state === "trouble" && <Trouble place={place} doing={doing} />
      )}
      {(!program || locked || doing.state === "trouble") && (
        <div className="buttons">
          <button type="submit" className="button main" disabled={busy}>
            {t(program && !locked ? "add.again" : "add.connect")}
          </button>
        </div>
      )}
    </form>
  );
}

function Trouble({ place, doing }: { place: Place; doing: { code: string; detail?: string } }) {
  const { name } = place;
  const program = PROGRAMS.includes(place.kind);
  const away = doing.code === "unreachable" || doing.code === "silent";
  let text = problem(doing.code);
  let link: [string, string] | undefined;
  if (program && away) {
    text = t(place.kind === "lmstudio" ? "add.start_lmstudio" : "add.start_program", { name });
    link = [PAGES[place.kind] as string, t("add.get_program", { name })];
  } else if (program && doing.code === "no_models_there") text = t("add.empty_program", { name });
  else if (place.needs_key && away) text = t("add.no_internet", { name });
  else if (away) text = t("add.no_answer");
  else if (doing.code === "wrong_key")
    text = place.kind === "address" ? t("add.wrong_key_there") : t("add.wrong_key", { name });
  else if (doing.code === "no_credit" && place.billing) {
    text = t("add.no_credit");
    link = [place.billing, t("add.add_credit", { name })];
  }
  return (
    <div className="refused" role="alert">
      <p>
        {text}{" "}
        {link && (
          <a href={link[0]} target="_blank" rel="noreferrer">
            {link[1]}
          </a>
        )}
      </p>
      {doing.detail && !away && <p className="soft">{t("problem.detail", { detail: doing.detail })}</p>}
    </div>
  );
}

// --- which of many models

export function Choose({ source, models, done }: { source: Source; models: Model[]; done: () => void }) {
  const [text, setText] = useState("");
  const [chosen, setChosen] = useState(() => new Set(source.models.map((one) => one.name)));
  const [trouble, setTrouble] = useState("");
  const found = useMemo(() => {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean);
    return models.filter((one) => {
      const name = `${one.label} ${one.name}`.toLowerCase();
      return words.every((word) => name.includes(word));
    });
  }, [models, text]);
  const save = async () => {
    if (!chosen.size) return setTrouble(t("add.missing_choice"));
    try {
      const names = models.filter((one) => chosen.has(one.name)).map((one) => one.name);
      await actions.changeSource(source.id, { models: names });
      done();
    } catch (error) {
      setTrouble(problem(error instanceof Problem ? error.code : "unknown"));
    }
  };
  return (
    <div className="form choose">
      <p>
        {t("add.which")}{" "}
        <span className="soft">
          {t("add.which_why", {
            name: source.name,
            count: t("settings.models_count", { count: models.length }),
          })}
        </span>
      </p>
      <div className="ask">
        <Search size={16} />
        <input
          value={text}
          onChange={(event) => setText(event.target.value)}
          placeholder={t("model.find")}
          aria-label={t("model.find")}
          autoComplete="off"
          spellCheck={false}
          dir="auto"
          // biome-ignore lint/a11y/noAutofocus: the first thing to do in this window
          autoFocus
        />
      </div>
      <ul className="rows ticks">
        {found.slice(0, 200).map((one) => (
          <li key={one.name}>
            <label>
              <input
                type="checkbox"
                checked={chosen.has(one.name)}
                onChange={(event) => {
                  const next = new Set(chosen);
                  if (event.target.checked) next.add(one.name);
                  else next.delete(one.name);
                  setChosen(next);
                  setTrouble("");
                }}
              />
              <bdi className="one">{one.label}</bdi>
              {one.size !== undefined && <small>{size(one.size)}</small>}
            </label>
          </li>
        ))}
      </ul>
      {!found.length && <p className="soft">{t("model.nothing", { text })}</p>}
      {trouble && (
        <p className="refused" role="alert">
          {trouble}
        </p>
      )}
      <div className="buttons">
        <button type="button" className="button main" onClick={save}>
          {t("add.chosen", {
            count:
              chosen.size === 1
                ? t("settings.models_one")
                : t("settings.models_count", { count: chosen.size }),
          })}
        </button>
      </div>
    </div>
  );
}
