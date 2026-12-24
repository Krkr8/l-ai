import { BellRing } from "lucide-react";
import * as actions from "../state/actions";
import { attempt } from "../state/page";
import { useKnown } from "../state/store";
import { t } from "../words";

/** Reminders whose time has come. They stay until the person says so, on every device. */
export function Reminded() {
  const all = useKnown((known) => known.reminders);
  const told = all.filter((one) => one.told);
  return (
    <div className="reminded" role="status">
      {told.map((one) => (
        <div key={one.id}>
          <BellRing size={18} />
          <span className="two">
            <strong dir="auto">{one.text}</strong>
            <small>{t("own.was_for", { time: one.at.slice(11) })}</small>
          </span>
          <button
            type="button"
            className="button"
            onClick={() => attempt(actions.readReminder(one.id, true))}
          >
            {t("own.later")}
          </button>
          <button
            type="button"
            className="button main"
            onClick={() => attempt(actions.readReminder(one.id, false))}
          >
            {t("own.read")}
          </button>
        </div>
      ))}
    </div>
  );
}
