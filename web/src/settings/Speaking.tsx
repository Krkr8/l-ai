import { ArrowDownToLine, Square, Trash2, Volume2 } from "lucide-react";
import { useEffect, useId } from "react";
import { Fetching, SPEECH, VOICE } from "../models/Fetching";
import { Choice } from "../pieces/Choice";
import * as actions from "../state/actions";
import { canPlay, quiet, readAloud, reading } from "../state/aloud";
import { attempt, say } from "../state/page";
import { useHere, useKnown } from "../state/store";
import { SPOKEN, type Speech } from "../state/types";
import { language, number, size, t } from "../words";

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

export const GetSpeech = () => (
  <Getting
    id={SPEECH}
    has={useKnown((known) => known.speech)}
    needs={(size) => t("speak.model", { size })}
    name="Whisper"
    fetch={actions.fetchSpeech}
    remove={actions.removeSpeech}
  />
);

export const GetVoice = () => (
  <Getting
    id={VOICE}
    has={useKnown((known) => known.voice)}
    needs={(size) => t("aloud.model", { size })}
    name="Supertonic"
    fetch={actions.fetchVoice}
    remove={actions.removeVoice}
  />
);

type GettingProps = {
  /** Of its download. */
  id: string;
  has: Speech;
  needs: (size: string) => string;
  name: string;
  fetch: () => Promise<unknown>;
  remove: () => Promise<unknown>;
};

/** What it needs once: fetching it, how far that is, and removing it again. */
function Getting({ id, has, needs, name, fetch, remove }: GettingProps) {
  const on_its_way = useKnown((known) => known.downloads.find((one) => one.id === id));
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
        {t(has.ready ? "speak.ready" : "speak.needs")}
        <small>
          {needs(size(has.size))}
          {!here && !has.ready && ` ${t("devices.there")}`}
        </small>
      </span>
      {here && !has.ready && (
        <button type="button" className="button main" onClick={() => attempt(fetch())}>
          <ArrowDownToLine size={16} />
          {t("offer.get")}
        </button>
      )}
      {here && has.ready && (
        <button
          type="button"
          className="button"
          onClick={async () => {
            if (await attempt(remove())) say(t("settings.removed", { name }));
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

/** Listening instead of reading. */
export function ReadingAloud() {
  const { can, ready } = useKnown((known) => known.voice);
  if (!can || !canPlay()) return null;
  return (
    <section id="aloud">
      <h2>{t("aloud.title")}</h2>
      <p className="soft">{t("aloud.why")}</p>
      <GetVoice />
      {ready && <Voices />}
    </section>
  );
}

const HIGH = 5; // of the voices. The others are low
const VOICES = Array.from({ length: 10 }, (_, at) => at);
const SAMPLE = "sample";

function Voices() {
  const voice = useKnown((known) => known.settings.voice);
  const heard = reading.use().what === SAMPLE;
  const id = useId();
  useEffect(() => () => void (reading.get().what === SAMPLE && quiet()), []);
  return (
    <div className="setting">
      <label htmlFor={id}>{t("aloud.voice")}</label>
      <div className="buttons">
        <button
          type="button"
          className="button"
          onClick={() => (heard ? quiet() : void attempt(readAloud(SAMPLE, t("aloud.sample"))))}
        >
          {heard ? <Square size={14} /> : <Volume2 size={16} />}
          {t(heard ? "aloud.stop" : "aloud.try")}
        </button>
        <Choice
          id={id}
          value={String(voice)}
          options={VOICES.map((one) => ({
            value: String(one),
            name: t(one < HIGH ? "aloud.high" : "aloud.low", { number: number((one % HIGH) + 1) }),
          }))}
          change={(chosen) => {
            quiet();
            void attempt(actions.changeSettings({ voice: Number(chosen) }));
          }}
        />
      </div>
    </div>
  );
}
