import { Cloud, Pause } from "lucide-react";
import * as actions from "../state/actions";
import { useChosen } from "../state/models";
import { attempt } from "../state/page";
import { useKnown } from "../state/store";
import { t } from "../words";

/** What has to be said above the message box: that the AI is paused, or what a cloud model means. */
export function Above({ chat, project }: { chat: string | null; project: string | null }) {
  const { choice } = useChosen(chat, project);
  const paused = useKnown((known) => known.local.paused);
  const told = useKnown((known) => known.settings.cloud_known);
  if (choice?.model.away && !told)
    return (
      <div className="above" role="status">
        <Cloud size={18} className="away" />
        <p>{t("model.first", { name: choice.source.name })}</p>
        <button
          type="button"
          className="button"
          onClick={() => attempt(actions.changeSettings({ cloud_known: true }))}
        >
          {t("model.understood")}
        </button>
      </div>
    );
  if (paused && choice && !choice.model.away)
    return (
      <div className="above" role="status">
        <Pause size={18} />
        <p>{t("pause.told")}</p>
        <button type="button" className="button" onClick={() => attempt(actions.pauseAI(false))}>
          {t("pause.resume")}
        </button>
      </div>
    );
  return null;
}

/** The place below the message box is always there, so nothing moves when another model is chosen. */
export function Below({ chat, project }: { chat: string | null; project: string | null }) {
  const { choice } = useChosen(chat, project);
  const without = useKnown((known) => known.main.tokens > 0 && !known.settings.main_to_clouds);
  return (
    <p className="below">
      {choice?.model.away && (
        <span key={choice.source.id}>
          <Cloud size={13} />
          {t(without ? "model.goes_to_without" : "model.goes_to", { name: choice.source.name })}
        </span>
      )}
    </p>
  );
}
