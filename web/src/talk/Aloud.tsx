import { LoaderCircle, Square, Volume2 } from "lucide-react";
import { useState } from "react";
import { Sheet } from "../pieces/Sheet";
import { GetVoice } from "../settings/Speaking";
import { canPlay, quiet, readAloud, reading } from "../state/aloud";
import { attempt } from "../state/page";
import { useKnown } from "../state/store";
import { t } from "../words";

/** Reads a reply aloud, or stops that. */
export function Aloud({ message, text }: { message: string; text: string }) {
  const voice = useKnown((known) => known.voice);
  const { what, begun } = reading.use();
  const [getting, setGetting] = useState(false);
  if (!voice.can || !canPlay()) return null;
  const mine = what === message;
  const begin = () => {
    setGetting(false);
    void attempt(readAloud(message, text));
  };
  const label = t(mine ? "aloud.stop" : "aloud.start");
  return (
    <>
      <button
        type="button"
        className="icon"
        aria-label={label}
        data-tip={label}
        data-reading={mine || undefined}
        aria-busy={(mine && !begun) || undefined}
        onClick={() => (mine ? quiet() : voice.ready ? begin() : setGetting(true))}
      >
        {!mine ? (
          <Volume2 size={16} />
        ) : begun ? (
          <Square size={13} fill="currentColor" />
        ) : (
          <LoaderCircle size={16} className="turning" />
        )}
      </button>
      <Sheet open={getting} close={() => setGetting(false)} title={t("aloud.title")}>
        <p className="soft">{t("aloud.why")}</p>
        <GetVoice />
        {voice.ready && (
          <div className="buttons">
            <button type="button" className="button main" onClick={begin}>
              <Volume2 size={16} />
              {t("aloud.start")}
            </button>
          </div>
        )}
      </Sheet>
    </>
  );
}
