import { ArrowDownToLine, Trash2 } from "lucide-react";
import { useId } from "react";
import { Fetching, SPEECH } from "../models/Fetching";
import { Choice } from "../pieces/Choice";
import * as actions from "../state/actions";
import { attempt, say } from "../state/page";
import { useHere, useKnown } from "../state/store";
import { SPOKEN } from "../state/types";
import { language, size, t } from "../words";

/** Speaking instead of typing. */
export function Speaking() {
  const can = useKnown((known) => known.speech.can);
  if (!can) return null;
  return (
    <section id="speaking">
      <h2>{t("speak.title")}</h2>
      <p className="soft">{t("speak.why")}</p>
      <GetSpeech />
      <Spoken />
    </section>
  );
}

/** What it needs once: fetching it, how far that is, and removing it again. */
export function GetSpeech() {
  const speech = useKnown((known) => known.speech);
  const on_its_way = useKnown((known) => known.downloads.find((one) => one.id === SPEECH));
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
        {t(speech.ready ? "speak.ready" : "speak.needs")}
        <small>
          {t("speak.model", { size: size(speech.size) })}
          {!here && !speech.ready && ` ${t("devices.there")}`}
        </small>
      </span>
      {here && !speech.ready && (
        <button type="button" className="button main" onClick={() => attempt(actions.fetchSpeech())}>
          <ArrowDownToLine size={16} />
          {t("offer.get")}
        </button>
      )}
      {here && speech.ready && (
        <button
          type="button"
          className="button"
          onClick={async () => {
            if (await attempt(actions.removeSpeech())) say(t("settings.removed", { name: "Whisper" }));
          }}
        >
          <Trash2 size={16} />
          {t("settings.remove")}
        </button>
      )}
    </div>
  );
}

export function Spoken() {
  const spoken = useKnown((known) => known.settings.speech);
  const names = new Intl.DisplayNames(language(), { type: "language" });
  const id = useId();
  return (
    <div className="setting">
      <label htmlFor={id}>
        {t("speak.language")}
        <small>{t("speak.language_why")}</small>
      </label>
      <Choice
        id={id}
        value={spoken}
        options={[
          { value: "auto", name: t("speak.auto") },
          ...SPOKEN.map((one) => ({ value: one, name: names.of(one) ?? one })),
        ]}
        change={(speech) => attempt(actions.changeSettings({ speech }))}
      />
    </div>
  );
}
