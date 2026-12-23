import { CircleAlert } from "lucide-react";
import { whyNot } from "../connectors/Action";
import { seen } from "../connectors/values";
import { Markdown } from "../markdown/Markdown";
import * as actions from "../state/actions";
import { attempt, say, scheduling } from "../state/page";
import { go } from "../state/route";
import { useKnown } from "../state/store";
import type { FactsData, Part, ScheduledData } from "../state/types";
import { problem, t, type Word } from "../words";
import { clock, dayAfter, dayFrom, wholeDay } from "./times";

/** Above a message that came by itself: what it is, and which time it is for. */
export function Heading({ data, created }: { data: ScheduledData; created: number }) {
  const late = data.slot !== null && created - new Date(data.slot).getTime() / 1000 > LATE;
  const then = new Date(created * 1000);
  const now = clock(`${then.getHours()}:${then.getMinutes()}`);
  const slot = data.slot ?? `${data.day}T`;
  const day = wholeDay(slot);
  const time = data.slot ? clock(slot.slice(11, 16)) : now;
  return (
    <header className="scheduled">
      <h2 dir="auto">{data.name}</h2>
      <p>
        {!late
          ? t("schedule.at", { day, time })
          : slot.startsWith(data.day)
            ? t("schedule.late", { day, time, now })
            : t("schedule.late_day", { day, time, now, later: wholeDay(data.day) })}
      </p>
    </header>
  );
}
const LATE = 10 * 60;

/** What couldn't be looked up. It comes before everything else, because the rest isn't the whole truth without it. */
export function Trouble({ part }: { part: Part }) {
  const { trouble } = part.data as unknown as FactsData;
  return trouble.map((one, index) => (
    <p key={index} className="stuck-line">
      <CircleAlert size={17} />
      <span>
        {why(one.problem, one.from)}
        {one.connector && <WayOut id={one.connector} />}
      </span>
    </p>
  ));
}

/** What the person can do about it: look at the tools that wait, sign in again, or switch it on right here. */
export function WayOut({ id }: { id: string }) {
  const there = useKnown((known) => known.connectors.find((one) => one.id === id));
  if (!there) return null;
  const word: Word | false = !there.on
    ? "connector.to_switch_on"
    : there.state === "unseen"
      ? "connector.look_at_tools"
      : there.state === "sign_in" && "connector.sign_in";
  if (!word) return null;
  const help = async () => {
    if (there.on) return go({ at: "connector", connector: id });
    await actions.changeConnector(id, { on: true });
    say(t("connector.is_on", { name: there.name }));
  };
  return (
    <>
      {" "}
      <button type="button" className="link" onClick={() => attempt(help())}>
        {t(word)}
      </button>
    </>
  );
}

/** What was found, exactly as it stands there. No model has touched it. */
export function Facts({
  part,
  about,
  paused,
  told,
}: {
  part: Part;
  about: ScheduledData;
  paused: boolean;
  told?: boolean; // whether words stand above it, which say it already when there is nothing
}) {
  const today = about.day;
  const data = part.data as unknown as FactsData;
  const several = new Set(data.groups.flatMap((group) => group.entries.map((one) => one.from))).size > 1;
  const nothing = !told && data.looked && !data.groups.length && !data.texts.length && !data.trouble.length;
  return (
    <div className="facts">
      {data.why && data.why !== "nowhere" && (
        <p className="aside">{whyNoWords(data.why, paused, dayAfter(today, data.ahead))}</p>
      )}
      {!data.looked && <Nowhere id={about.scheduled} sure={data.why === "nowhere"} />}
      {data.groups.map((group) => (
        <section key={group.what} data-what={group.what}>
          <h3>{t(`schedule.group_${group.what}`)}</h3>
          <ul>
            {group.entries.map((one, index) => (
              <li key={index}>
                <span className="when">
                  {one.day && group.what !== "today" ? dayFrom(one.day, today) : ""}
                  {one.day && group.what !== "today" && one.time ? t("value.comma") : ""}
                  {one.time && <span className="time">{clock(one.time)}</span>}
                </span>
                <span dir="auto">
                  {seen(one.title)}
                  {several && <small> {one.from}</small>}
                </span>
              </li>
            ))}
            {group.count > group.entries.length && (
              <li>
                <span className="when" />
                <small>{t("schedule.and_more", { count: group.count - group.entries.length })}</small>
              </li>
            )}
          </ul>
        </section>
      ))}
      {data.texts.map((one, index) => (
        <section key={index}>
          <h3 dir="auto">{one.from}</h3>
          <Markdown text={one.text} arriving={false} />
        </section>
      ))}
      {nothing && <p className="aside">{t("schedule.nothing_due")}</p>}
    </div>
  );
}

/** The ready-made messages are about what is due. Without a place to look, nobody can know that. */
function Nowhere({ id, sure }: { id: string; sure: boolean }) {
  const row = useKnown((known) => known.scheduled.find((one) => one.id === id));
  if (!sure && !(row?.example && !row.lookups.length)) return null;
  return (
    <p className="aside">
      {t("schedule.nowhere")}{" "}
      {row && (
        <button type="button" className="link" onClick={() => scheduling.set({ id })}>
          {t("schedule.choose_where")}
        </button>
      )}
    </p>
  );
}

function whyNoWords(why: string, paused: boolean, until: string): string {
  if (why === "partly") return t("schedule.why_partly", { day: wholeDay(until) });
  if (why === "paused") return t(paused ? "schedule.why_paused" : "schedule.why_was_paused");
  if (why === "untrue") return t("schedule.why_untrue");
  if (why === "private") return t("schedule.why_private");
  if (why === "live") return t("schedule.why_live");
  if (why === "no_model") return t("schedule.why_no_model");
  return t("schedule.why_other", { why: problem(why) });
}

export function why(code: string, name: string): string {
  const own: Record<string, Word> = {
    removed: "schedule.trouble_removed",
    switched_off: "schedule.trouble_off",
    unseen: "schedule.trouble_unseen",
    nothing_fits: "schedule.nothing_fits",
    said_error: "schedule.trouble_error",
  };
  const word = own[code];
  return word ? t(word, { name }) : whyNot(code, name) || t("schedule.trouble_error", { name });
}
