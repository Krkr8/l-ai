import { Cloud, History } from "lucide-react";
import { memo, type ReactNode, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { Toggle } from "../models/Picker";
import * as actions from "../state/actions";
import { choose, save, work, write } from "../state/mainfile";
import { useChosen } from "../state/models";
import { attempt, seekingLine } from "../state/page";
import { useKnown } from "../state/store";
import { Top } from "../Top";
import { IconButton } from "../talk/Message";
import { t } from "../words";
import { Versions } from "./Versions";

/** The main file as a sheet of paper: one text, saved by itself. */
export function MainPage() {
  const [versions, setVersions] = useState(false);
  const problem = useKnown((known) => known.main.problem);
  const { trouble } = work.use();
  useEffect(() => {
    const leaving = () => void save(true);
    addEventListener("pagehide", leaving);
    return () => {
      removeEventListener("pagehide", leaving);
      void save();
    };
  }, []);
  return (
    <main className="talk" id="talk">
      <Top end={<State />}>
        <h1 className="title">{t("main.title")}</h1>
        <IconButton label={t("main.versions")} onClick={() => setVersions(true)}>
          <History size={18} />
        </IconButton>
      </Top>
      {problem ? (
        <Told>{t(`main.${problem}`)}</Told>
      ) : (
        trouble === "conflict" && (
          <Told>
            <p>{t("main.conflict")}</p>
            <div className="buttons">
              <button type="button" className="button" onClick={() => attempt(choose("other"))}>
                {t("main.use_other")}
              </button>
              <button type="button" className="button main" onClick={() => attempt(choose("mine"))}>
                {t("main.use_mine")}
              </button>
            </div>
          </Told>
        )
      )}
      <Paper fixed={problem !== null || trouble === "conflict"} />
      <Foot />
      <Versions open={versions} close={() => setVersions(false)} />
    </main>
  );
}

const Told = ({ children }: { children: ReactNode }) => (
  <div className="told" role="alert">
    {children}
  </div>
);

function State() {
  const { text, saved, trouble } = work.use();
  const [typed, setTyped] = useState(false);
  useEffect(() => {
    if (text !== saved) setTyped(true);
  }, [text, saved]);
  return (
    <span className="state" role="status">
      {trouble === "failed"
        ? t("main.not_saved")
        : typed && trouble === null
          ? t(text === saved ? "main.saved" : "main.saving")
          : ""}
    </span>
  );
}

const COLOURED = 60_000; // letters up to which headings get their colour

/** A plain text field. The same text lies below it and gives the headings their colour. */
function Paper({ fixed }: { fixed: boolean }) {
  const { text } = work.use();
  const area = useRef<HTMLTextAreaElement>(null);
  const wanted = seekingLine.use();
  const coloured = text.length < COLOURED;
  useLayoutEffect(() => {
    const field = area.current;
    if (!wanted || !field) return;
    seekingLine.set(null);
    const start = field.value.indexOf(wanted);
    if (start < 0) return;
    field.focus({ preventScroll: true });
    field.setSelectionRange(start, start + wanted.length);
    const line = field.value.slice(0, start).split("\n").length - 1;
    field.parentElement?.querySelectorAll(".ink > div")[line]?.scrollIntoView({ block: "center" });
  }, [wanted]);
  return (
    <div className="paper">
      <div className="column">
        <p className="why">{t("main.why")}</p>
        <div className="sheet-text" data-plain={!coloured || undefined}>
          <div className="ink" aria-hidden="true">
            {coloured ? text.split("\n").map((line, index) => <Line key={index} text={line} />) : text}
          </div>
          <textarea
            ref={area}
            value={text}
            onChange={(event) => write(event.target.value)}
            onBlur={() => void save()}
            readOnly={fixed}
            aria-label={t("main.title")}
            spellCheck={false}
            autoCapitalize="sentences"
          />
        </div>
      </div>
    </div>
  );
}

const Line = memo(function Line({ text }: { text: string }) {
  const signs = /^ {0,3}#{1,6}\s/.exec(text)?.[0];
  if (!signs) return <div>{text || "\u200b"}</div>;
  return (
    <div data-heading>
      <i>{signs}</i>
      {text.slice(signs.length)}
    </div>
  );
});

/** How much of a model's limit the file takes, and whether cloud models get it. */
function Foot() {
  const { tokens, path } = useKnown((known) => known.main);
  const clouds = useKnown((known) => known.settings.main_to_clouds);
  const any = useKnown((known) => known.sources.some((source) => source.models.some((model) => model.away)));
  const { choice } = useChosen(null);
  const id = useId();
  const limit = choice?.model.limit ?? 0;
  const share = limit ? tokens / limit : 0;
  const name = choice?.model.label ?? "";
  const percent = Math.max(1, Math.round(share * 100));
  return (
    <footer className="foot">
      <div className="size">
        {tokens > 0 && limit > 0 && (
          <>
            <div className="progress" aria-hidden="true">
              <i style={{ transform: `scaleX(${Math.min(1, Math.max(0.02, share / 0.3))})` }} />
            </div>
            <p data-full={share > 0.15 || undefined}>
              {share > 0.3
                ? t("main.too_long", { name })
                : share > 0.15
                  ? t("main.long", { name, percent })
                  : t("main.size", { name, percent })}
            </p>
          </>
        )}
        {path && (
          <p className="where">
            {t("main.where")} <bdi>{path}</bdi>
          </p>
        )}
      </div>
      {any && (
        <label htmlFor={id}>
          <Cloud size={15} className="away" />
          <span>{t("main.clouds")}</span>
          <Toggle
            id={id}
            on={clouds}
            change={(on) => attempt(actions.changeSettings({ main_to_clouds: on }))}
          />
        </label>
      )}
    </footer>
  );
}
