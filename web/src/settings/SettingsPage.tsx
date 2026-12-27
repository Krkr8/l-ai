import { FolderOpen } from "lucide-react";
import { type ComponentType, useEffect, useLayoutEffect, useRef, useState } from "react";
import { ConnectorList } from "../connectors/ConnectorList";
import { SavedPrompts } from "../prompts/Saved";
import * as actions from "../state/actions";
import { attempt } from "../state/page";
import { go } from "../state/route";
import { useKnown } from "../state/store";
import { type Mode, STYLES, type Style } from "../state/types";
import { Schedules } from "../today/ScheduleList";
import { LANGUAGES, type Language, t, type Word } from "../words";
import { Backups } from "./Backup";
import { About, OnThisDesktop } from "./Desktop";
import { OtherDevices } from "./Devices";
import { ImportChats } from "./Import";
import { keyName } from "./keys";
import { Models } from "./Models";
import { ReadingAloud, Speaking } from "./Speaking";

/** The pages of the settings, each with the sections on it. The first section is also the address of the page. */
type Page = { name: Word; parts: Record<string, ComponentType> };
const PAGES: [Page, ...Page[]] = [
  { name: "settings.general", parts: { look: Looks, desktop: OnThisDesktop, keys: Keyboard } },
  {
    name: "settings.assistant",
    parts: {
      assistant: Assistant,
      prompts: SavedPrompts,
      speaking: Speaking,
      aloud: ReadingAloud,
      scheduled: Schedules,
    },
  },
  { name: "settings.models", parts: { models: Models } },
  { name: "settings.connectors", parts: { connectors: ConnectorList } },
  { name: "settings.chats", parts: { chats: Chats, backup: Backups } },
  { name: "devices.title", parts: { devices: OtherDevices } },
  { name: "settings.about", parts: { about: About } },
];
const first = (page: Page) => Object.keys(page.parts)[0];

export function SettingsPage({ part }: { part: string | undefined }) {
  const page = useRef<HTMLDivElement>(null);
  const loaded = useKnown((known) => known.loaded);
  const open = PAGES.find((one) => part && Object.hasOwn(one.parts, part)) ?? PAGES[0];
  // biome-ignore lint/correctness/useExhaustiveDependencies: everything above gets its height only when it is loaded
  useLayoutEffect(() => {
    page.current
      ?.querySelector(".pages [aria-current]")
      ?.scrollIntoView({ block: "nearest", inline: "center" });
    if (part && part !== first(open)) page.current?.querySelector(`#${CSS.escape(part)}`)?.scrollIntoView();
    else page.current?.scrollTo(0, 0);
  }, [part, loaded]);
  return (
    <div className="settings" ref={page}>
      <div className="column in-pages">
        <h1>{t("settings.title")}</h1>
        <nav className="pages" aria-label={t("settings.title")}>
          {PAGES.map((one) => (
            <button
              key={one.name}
              type="button"
              aria-current={one === open ? "page" : undefined}
              // "Back" leaves the settings, however many of their pages were looked at.
              onClick={() => go({ at: "settings", part: first(one) }, true)}
            >
              {t(one.name)}
            </button>
          ))}
        </nav>
        <div>
          {Object.entries(open.parts).map(([id, Part]) => (
            <Part key={id} />
          ))}
        </div>
      </div>
    </div>
  );
}

function Looks() {
  return (
    <section id="look">
      <h2>{t("settings.look")}</h2>
      <Look />
    </section>
  );
}

function Chats() {
  return (
    <section id="chats">
      <h2>{t("side.chats")}</h2>
      <div className="setting">
        <span>
          {t("chats.title")}
          <small>{t("chats.short")}</small>
        </span>
        <button type="button" className="button" onClick={() => go({ at: "chats" })}>
          {t("chats.show")}
        </button>
      </div>
      <div className="setting">
        <span>
          {t("deleted.title")}
          <small>{t("deleted.short")}</small>
        </span>
        <button type="button" className="button" onClick={() => go({ at: "deleted" })}>
          {t("deleted.open")}
        </button>
      </div>
      <SaveAll />
      <ImportChats />
    </section>
  );
}

function Keyboard() {
  return (
    <section id="keys" className="for-keys">
      <h2>{t("settings.keys")}</h2>
      <dl className="keys">
        <Keys name={t("side.search")} keys={["Ctrl", "K"]} />
        <Keys name={t("side.new")} keys={["Ctrl", "Shift", "O"]} />
        <Keys name={t("settings.key_send")} keys={["Enter"]} />
        <Keys name={t("settings.key_line")} keys={["Shift", "Enter"]} />
        <Keys name={t("box.stop")} keys={["Esc"]} />
      </dl>
    </section>
  );
}

const Keys = ({ name, keys }: { name: string; keys: string[] }) => (
  <div>
    <dt>{name}</dt>
    <dd dir="ltr">
      {keys.map((key) => (
        <kbd key={key}>{keyName(key)}</kbd>
      ))}
    </dd>
  </div>
);

const MODES: [Mode, Word][] = [
  ["system", "settings.system"],
  ["light", "settings.light"],
  ["dark", "settings.dark"],
];

export function Look() {
  const { style, mode, language } = useKnown((known) => known.settings);
  return (
    <>
      <fieldset className="switch">
        <legend>{t("settings.language")}</legend>
        {(["system", ...Object.keys(LANGUAGES)] as Language[]).map((one) => (
          <label key={one}>
            <input
              type="radio"
              name="language"
              checked={language === one}
              onChange={() => attempt(actions.changeSettings({ language: one }))}
            />
            <span {...(one === "system" ? {} : { lang: one })}>
              {one === "system" ? t("settings.system") : LANGUAGES[one]}
            </span>
          </label>
        ))}
      </fieldset>
      <fieldset className="switch">
        <legend>{t("settings.mode")}</legend>
        {MODES.map(([one, name]) => (
          <label key={one}>
            <input
              type="radio"
              name="mode"
              checked={mode === one}
              onChange={() => attempt(actions.changeSettings({ mode: one }))}
            />
            <span>{t(name)}</span>
          </label>
        ))}
      </fieldset>
      <fieldset className="styles">
        <legend>{t("settings.style")}</legend>
        {STYLES.map((one) => (
          <label key={one}>
            <input
              type="radio"
              name="style"
              checked={style === one}
              onChange={() => attempt(actions.changeSettings({ style: one }))}
            />
            <Preview style={one} />
            <strong>{t(`style.${one}`)}</strong>
            <span>{t(`style.${one}.about`)}</span>
          </label>
        ))}
      </fieldset>
    </>
  );
}

/** A tiny conversation in the colours of a style, light and dark. */
const Preview = ({ style }: { style: Style }) => (
  <div className="preview" aria-hidden="true">
    {(["light", "dark"] as const).map((mode) => (
      <div key={mode} data-style={style} data-mode={mode}>
        <i className="bubble" />
        <i />
        <i />
        <i className="tone" />
      </div>
    ))}
  </div>
);

/** Every chat as text, for reading them without L-Ai. */
function SaveAll() {
  const here = useKnown((known) => known.here);
  const some = useKnown((known) => known.chats.some((chat) => !chat.temporary));
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState<{ name: string; path: string; chats: number }>();
  if (!here || !some) return null;
  const save = async () => {
    setSaving(true);
    setSaved(await attempt(actions.saveAllChats()));
    setSaving(false);
  };
  return (
    <>
      <div className="setting">
        <span>
          {t("export.title")}
          <small>{t("export.why")}</small>
        </span>
        <button type="button" className="button" onClick={save} disabled={saving}>
          {t(saving ? "export.saving" : "export.save")}
        </button>
      </div>
      {saved && (
        <p className="saved" role="status">
          <span>{t("export.saved", { count: saved.chats, name: saved.name })}</span>{" "}
          <button type="button" className="link" onClick={() => attempt(actions.showSaved(saved.path))}>
            <FolderOpen size={15} />
            {t("backup.show")}
          </button>
        </p>
      )}
    </>
  );
}

function Assistant() {
  const name = useKnown((known) => known.settings.name);
  const [text, setText] = useState(name);
  const [saved, setSaved] = useState(false);
  const before = useRef(name);
  useEffect(() => {
    if (before.current !== name) setText(name);
    before.current = name;
  }, [name]);
  const save = async () => {
    const wanted = text.trim();
    if (!wanted) return setText(name);
    if (wanted === name) return;
    if (await attempt(actions.changeSettings({ name: wanted }))) setSaved(true);
  };
  return (
    <section id="assistant">
      <h2>{t("settings.assistant")}</h2>
      <label className="line">
        <span>{t("settings.name")}</span>
        <input
          className="input"
          value={text}
          maxLength={40}
          dir="auto"
          onChange={(event) => {
            setText(event.target.value);
            setSaved(false);
          }}
          onBlur={save}
          onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
        />
      </label>
      <p className="soft">
        {t("settings.name_why")} <span role="status">{saved && t("settings.saved")}</span>
      </p>
    </section>
  );
}
