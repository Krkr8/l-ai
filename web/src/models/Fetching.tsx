import { ArrowDownToLine, CircleAlert, Pause, Play, X } from "lucide-react";
import * as actions from "../state/actions";
import { attempt, say } from "../state/page";
import { go, type Route } from "../state/route";
import { useKnown } from "../state/store";
import type { Download } from "../state/types";
import { size, t, type Word } from "../words";

const part = (one: Download) => (one.size ? Math.min(1, one.got / one.size) : 0);

function left({ size, got, speed }: Download): string {
  const seconds = (size - got) / speed;
  if (seconds < 50) return t("download.left_seconds");
  const minutes = Math.round(seconds / 60);
  if (minutes <= 1) return t("download.left_minute");
  if (minutes < 100) return t("download.left_minutes", { count: minutes });
  return t("download.left_hours", { count: Math.round(minutes / 60) });
}

export function trouble({ problem }: Download): string {
  if (!problem) return "";
  if (problem.kind === "no_space")
    return problem.need
      ? t("download.no_space", { need: size(problem.need), free: size(problem.free ?? 0) })
      : t("download.no_space_short");
  return t(`download.${problem.kind}` as Word);
}

function state(one: Download): string {
  const values = { got: size(one.got), size: size(one.size) };
  if (one.state === "waiting") return t("download.waiting");
  if (one.state === "checking") return t("download.checking");
  if (one.state === "paused") return t("download.paused", values);
  const progress = t("download.progress", values);
  return one.speed && one.state === "running" ? `${progress}, ${left(one)}` : progress;
}

/** A download on its way, with everything that can be done about it. */
export function Fetching({ one }: { one: Download }) {
  const stopped = one.state === "paused" || one.state === "failed";
  return (
    <div className="fetching" data-stopped={stopped || undefined}>
      <div className="name">
        <strong>{one.name}</strong>
        <span>{state(one)}</span>
      </div>
      <div
        className="progress"
        role="progressbar"
        aria-label={t("download.label", { name: one.name })}
        aria-valuenow={Math.round(part(one) * 100)}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <i style={{ transform: `scaleX(${part(one)})` }} />
      </div>
      <div className="buttons">
        {stopped ? (
          <button
            type="button"
            className="button"
            onClick={() => attempt(OTHERS[one.id]?.fetch() ?? actions.fetchModel(one.id))}
          >
            <Play size={15} />
            {t("download.resume")}
          </button>
        ) : (
          <button type="button" className="button" onClick={() => attempt(actions.pauseDownload(one.id))}>
            <Pause size={15} />
            {t("download.pause")}
          </button>
        )}
        <button
          type="button"
          className="button"
          onClick={async () => {
            if (await attempt(actions.dropDownload(one.id))) say(t("download.cancelled"));
          }}
        >
          <X size={15} />
          {t("download.cancel")}
        </button>
      </div>
      {one.problem && (
        <p className="refused" role="alert">
          {trouble(one)}
        </p>
      )}
    </div>
  );
}

export const PYTHON = "python"; // what small programs run in
export const SPEECH = "speech";
export const VOICE = "voice";
const PROGRAMS = "l-ai-programs";
/** Those that aren't models: how each goes on, and where it is shown. */
const OTHERS: Record<string, { fetch: () => Promise<unknown>; at: Route }> = {
  [PYTHON]: { fetch: () => actions.fetchFor(PROGRAMS), at: { at: "connector", connector: PROGRAMS } },
  [SPEECH]: { fetch: actions.fetchSpeech, at: { at: "settings", part: "speaking" } },
  [VOICE]: { fetch: actions.fetchVoice, at: { at: "settings", part: "aloud" } },
};

/** The program for model files is fetched along with a model, and needs no word of its own. */
const useAll = () => useKnown((known) => known.downloads).filter((one) => one.id !== "llama.cpp");

/** Those of models. */
export const useDownloads = (): Download[] => useAll().filter((one) => !OTHERS[one.id]);

/** A line in the sidebar, so that a download is never forgotten. */
export function FetchingEntry({ onClick }: { onClick: () => void }) {
  const one = useAll().sort((a, b) => Number(a.id in OTHERS) - Number(b.id in OTHERS))[0];
  if (!one) return null;
  const stopped = one.state === "paused" || one.state === "failed";
  return (
    <button
      type="button"
      className="entry fetching-entry"
      onClick={() => {
        go(OTHERS[one.id]?.at ?? { at: "settings", part: "models" });
        onClick();
      }}
    >
      {stopped ? <CircleAlert size={17} /> : <ArrowDownToLine size={17} />}
      <span>
        {stopped ? t("download.side_stopped") : t("download.side", { percent: Math.floor(part(one) * 100) })}
      </span>
      <i className="thin" style={{ transform: `scaleX(${part(one)})` }} />
    </button>
  );
}
