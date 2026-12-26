import { Check, LoaderCircle, Mic, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Sheet } from "../pieces/Sheet";
import { GetSpeech, Spoken } from "../settings/Speaking";
import * as actions from "../state/actions";
import { quiet } from "../state/aloud";
import { attempt } from "../state/page";
import { canListen, type Listening, LONGEST, listen } from "../state/speaking";
import { useKnown } from "../state/store";
import { t } from "../words";

const BARS = 96; // enough for the widest row. A narrow one shows the newest

/**
 * Speaking instead of typing. While it listens it takes the whole row, and [busy] tells that. What was said goes to
 * [heard], also when the person has gone on to another chat meanwhile.
 */
export function Speak({ busy, heard }: { busy: (on: boolean) => void; heard: (text: string) => void }) {
  const speech = useKnown((known) => known.speech);
  const [state, setState] = useState<"quiet" | "opening" | "listening" | "writing">("quiet");
  const [getting, setGetting] = useState(false);
  const now = useRef<Listening | null>(null);
  const gone = useRef(false);
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true; // nothing listens on where nobody sees it
      now.current?.drop();
      now.current = null;
    };
  }, []);

  const to = (next: typeof state) => {
    if (gone.current) return;
    setState(next);
    busy(next === "listening" || next === "writing");
  };
  const begin = async () => {
    setGetting(false);
    if (state !== "quiet") return;
    quiet(); // it would hear L-Ai itself
    to("opening");
    const found = await attempt(listen());
    if (!found) return to("quiet");
    if (gone.current) return found.drop();
    now.current = found;
    to("listening");
  };
  const drop = () => {
    now.current?.drop();
    now.current = null;
    to("quiet");
    requestAnimationFrame(() => button.current?.focus());
  };
  const done = async () => {
    const listening = now.current;
    if (!listening) return;
    now.current = null;
    to("writing");
    const text = await attempt(listening.done().then(actions.wordsOf));
    to("quiet");
    if (text) heard(text);
    else requestAnimationFrame(() => button.current?.focus());
  };

  if (!speech.can || !canListen()) return null;
  if (state === "listening" && now.current)
    return <Hearing from={now.current} drop={drop} done={() => void done()} />;
  if (state === "writing")
    return (
      <div className="speak" role="status">
        <LoaderCircle size={17} className="turning" />
        {t("speak.writing")}
      </div>
    );
  return (
    <>
      <button
        ref={button}
        type="button"
        className="icon mic"
        aria-label={t("speak.start")}
        data-tip={t("speak.start")}
        disabled={state === "opening"}
        onClick={() => (speech.ready ? void begin() : setGetting(true))}
      >
        <Mic size={18} />
      </button>
      <Sheet open={getting} close={() => setGetting(false)} title={t("speak.title")}>
        <p className="soft">{t("speak.why")}</p>
        <GetSpeech />
        <Spoken />
        {speech.ready && (
          <div className="buttons">
            <button type="button" className="button main" onClick={() => void begin()}>
              <Mic size={16} />
              {t("speak.now")}
            </button>
          </div>
        )}
      </Sheet>
    </>
  );
}

function Hearing({ from, drop, done }: { from: Listening; drop: () => void; done: () => void }) {
  const bars = useRef<HTMLDivElement>(null);
  const finish = useRef<HTMLButtonElement>(null);
  const [seconds, setSeconds] = useState(0);
  const end = useRef(done);
  end.current = done;
  useEffect(() => finish.current?.focus(), []);
  useEffect(() => {
    const began = performance.now();
    const timer = setInterval(() => {
      const passed = Math.floor((performance.now() - began) / 1000);
      setSeconds(passed);
      if (passed >= LONGEST) end.current();
    }, 250);
    return () => clearInterval(timer);
  }, []);
  // The last few seconds run past, the newest beside the time. It changes too often for React.
  useEffect(() => {
    const heights = new Array<number>(BARS).fill(0);
    const timer = setInterval(() => {
      heights.shift();
      heights.push(from.level());
      const all = bars.current?.children ?? [];
      heights.forEach((height, at) => {
        const bar = all[at];
        if (bar instanceof HTMLElement) bar.style.transform = `scaleY(${0.12 + height * 0.88})`;
      });
    }, 80);
    return () => clearInterval(timer);
  }, [from]);
  return (
    // biome-ignore lint/a11y/useSemanticElements: a group of two buttons, not of fields
    <div
      className="speak"
      role="group"
      aria-label={t("speak.listening")}
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        event.stopPropagation();
        event.preventDefault();
        drop();
      }}
    >
      <button
        type="button"
        className="icon"
        aria-label={t("speak.drop")}
        data-tip={t("speak.drop")}
        onClick={drop}
      >
        <X size={18} />
      </button>
      <div className="bars" ref={bars} aria-hidden="true">
        {Array.from({ length: BARS }, (_, at) => (
          <i key={at} />
        ))}
      </div>
      <span className="passed" dir="ltr" role="timer">
        {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}
      </span>
      <button
        ref={finish}
        type="button"
        className="round"
        aria-label={t("speak.done")}
        data-tip={t("speak.done")}
        onClick={done}
      >
        <Check size={19} strokeWidth={2.25} />
      </button>
    </div>
  );
}
