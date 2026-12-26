import { Power, X } from "lucide-react";
import { useId, useState } from "react";
import { Markdown } from "../markdown/Markdown";
import { Toggle } from "../models/Picker";
import { Choice } from "../pieces/Choice";
import { CopyText } from "../pieces/Copy";
import * as actions from "../state/actions";
import { attempt } from "../state/page";
import { useDesktop, useKnown } from "../state/store";
import { ZOOMS } from "../state/types";
import { percent, t } from "../words";
import { pressed, shown } from "./keys";
import { ForReports } from "./Report";

/** What only the desktop app can do. In a browser there is nothing to see here. */
export function OnThisDesktop() {
  const desktop = useKnown((known) => known.desktop);
  const settings = useKnown((known) => known.settings);
  const base = useId();
  if (!useDesktop()) return null;
  return (
    <section id="desktop">
      <h2>{t("desktop.title")}</h2>
      <div className="setting">
        <label htmlFor={`${base}-zoom`}>
          {t("desktop.zoom")}
          <small>{t("desktop.zoom_why")}</small>
        </label>
        <Choice
          id={`${base}-zoom`}
          value={settings.zoom}
          options={ZOOMS.map((one) => ({ value: one, name: percent(one / 100) }))}
          change={(zoom) => attempt(actions.changeSettings({ zoom }))}
        />
      </div>
      <div className="setting">
        <label htmlFor={`${base}-keep`}>
          {t("desktop.keep")}
          <small>{t(desktop.tray ? "desktop.keep_tray" : "desktop.keep_no_tray")}</small>
        </label>
        <Toggle
          id={`${base}-keep`}
          on={settings.keep_running}
          change={(on) => attempt(actions.changeSettings({ keep_running: on }))}
        />
      </div>
      <div className="setting">
        <label htmlFor={`${base}-start`}>
          {t("desktop.start")}
          <small>{t(desktop.start === "failed" ? "desktop.start_failed" : "desktop.start_why")}</small>
        </label>
        <Toggle
          id={`${base}-start`}
          on={settings.start_with_system}
          change={(on) => attempt(actions.changeSettings({ start_with_system: on }))}
        />
      </div>
      {desktop.shortcut === "impossible" ? <ByHand command={desktop.command} /> : <Shortcut />}
      <div className="buttons">
        <button type="button" className="button" onClick={() => attempt(actions.quit())}>
          <Power size={16} />
          {t("desktop.quit")}
        </button>
      </div>
    </section>
  );
}

/** On Wayland no program may listen to keys that are meant for others, so the desktop has to do it. */
const ByHand = ({ command }: { command: string }) => (
  <div className="setting quick-by-hand">
    <div>
      {t("desktop.quick")}
      <small>{t("desktop.quick_by_hand")}</small>
    </div>
    <div className="command">
      {/* A long path may be broken anywhere, but not the dashes from their word. */}
      <code dir="ltr">
        {command.replace(/ --quick$/, " ")}
        {command.endsWith(" --quick") && <span>--quick</span>}
      </code>
      <CopyText text={command}>{t("desktop.copy_command")}</CopyText>
    </div>
  </div>
);

function Shortcut() {
  const keys = useKnown((known) => known.settings.shortcut);
  const state = useKnown((known) => known.desktop.shortcut);
  const [waiting, setWaiting] = useState(false);
  const id = useId();
  const change = (shortcut: string | null) => attempt(actions.changeSettings({ shortcut }));
  return (
    <div className="setting">
      <label htmlFor={id}>
        {t("desktop.quick")}
        <small role="status">
          {waiting
            ? t("desktop.press")
            : state === "taken" && keys
              ? t("desktop.taken", { keys: shown(keys) })
              : t("desktop.quick_why")}
        </small>
      </label>
      <span className="shortcut">
        <button
          id={id}
          type="button"
          className="button"
          aria-pressed={waiting}
          onClick={() => setWaiting(!waiting)}
          onBlur={() => setWaiting(false)}
          onKeyDown={(event) => {
            if (!waiting || event.key === "Tab") return;
            event.preventDefault();
            if (event.key === "Escape") return setWaiting(false);
            const found = pressed(event.nativeEvent);
            if (!found) return;
            setWaiting(false);
            void change(found);
          }}
        >
          {waiting ? "…" : keys ? <kbd dir="ltr">{shown(keys)}</kbd> : t("desktop.choose_keys")}
        </button>
        {keys && (
          <button
            type="button"
            className="icon"
            aria-label={t("desktop.no_keys")}
            data-tip={t("desktop.no_keys")}
            onClick={() => change(null)}
          >
            <X size={16} />
          </button>
        )}
      </span>
    </div>
  );
}

const RELEASES = "https://github.com/Krkr8/l-ai/releases/latest";

/** The version, and a newer one when there is one. */
export function About() {
  const there = useKnown((known) => known.version);
  const { to, version } = useKnown((known) => known.window);
  const { update } = useKnown((known) => known.desktop);
  const here = useDesktop();
  const look = useKnown((known) => known.settings.look_for_updates);
  const id = useId();
  const [asked, setAsked] = useState(false);
  const busy = ["looking", "fetching", "installing"].includes(update.state);
  const newer = update.version;
  return (
    <section id="about">
      <h2>{t("settings.about")}</h2>
      <p className="soft">
        {to ? t("settings.version_there", { version, there }) : t("settings.version", { version: there })}
      </p>
      {here && newer && (
        <div className="newer">
          <h3>{t("update.found", { version: newer })}</h3>
          {update.notes && <Markdown text={update.notes} arriving={false} />}
          {update.state === "failed" && <p role="alert">{t(`update.${update.why ?? "failed"}`)}</p>}
          {update.state === "fetching" ? (
            <p className="soft" role="status">
              <progress max={100} value={update.part ?? 0} />{" "}
              {t("update.fetching", { part: update.part ?? 0 })}
            </p>
          ) : update.state === "installing" ? (
            <p className="soft" role="status">
              {t("update.installing")}
            </p>
          ) : update.by_hand ? (
            <a className="button" href={RELEASES} target="_blank" rel="noreferrer">
              {t("update.get")}
            </a>
          ) : (
            <button
              type="button"
              className="button main"
              onClick={() => attempt(actions.desktop({ do: "install" }))}
            >
              {t("update.install")}
            </button>
          )}
        </div>
      )}
      {here && (
        <>
          <div className="setting">
            <label htmlFor={id}>
              {t("update.look")}
              <small>{t("update.look_why")}</small>
            </label>
            <Toggle
              id={id}
              on={look}
              change={(on) => attempt(actions.changeSettings({ look_for_updates: on }))}
            />
          </div>
          {!newer && (
            <div className="buttons">
              <button
                type="button"
                className="button"
                disabled={busy}
                onClick={() => {
                  setAsked(true);
                  void attempt(actions.desktop({ do: "look" }));
                }}
              >
                {t("update.now")}
              </button>
              <span className="soft" role="status">
                {update.state === "looking" && t("update.looking")}
                {update.state === "newest" && t("update.newest")}
                {asked && update.state === "unreachable" && t("update.unreachable")}
              </span>
            </div>
          )}
        </>
      )}
      <ForReports />
    </section>
  );
}
