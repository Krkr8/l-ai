import { ChevronLeft, PencilLine, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import * as actions from "../state/actions";
import { attempt, seeking } from "../state/page";
import { go } from "../state/route";
import { useKnown } from "../state/store";
import type { ActionState, Activity } from "../state/types";
import { Top } from "../Top";
import { language, t, type Word } from "../words";
import { titleOfTool, Values } from "./Action";
import { isOwn, ownInput } from "./own";
import { inOneLine } from "./values";

/** What was looked up and changed, where and when. */
export function ActivityPage() {
  const [all, setAll] = useState<Activity[]>();
  const [more, setMore] = useState(false);
  const [only, setOnly] = useState(false);
  // Whenever something happens in a chat, the newest are asked for again.
  const pulse = useKnown((known) => known.chats[0]?.updated);
  // biome-ignore lint/correctness/useExhaustiveDependencies: see above
  useEffect(() => {
    void attempt(actions.activity()).then((found) => {
      if (!found) return;
      setAll((before) => {
        const oldest = found.activity.at(-1)?.created ?? 0;
        return [...found.activity, ...(before ?? []).filter((one) => one.created < oldest)];
      });
      setMore((before) => before || found.more);
    });
  }, [pulse]);
  const earlier = async () => {
    const found = await attempt(actions.activity(all?.at(-1)?.created));
    if (!found) return;
    setAll([...(all ?? []), ...found.activity]);
    setMore(found.more);
  };
  const days = useMemo(() => byDay((all ?? []).filter((one) => one.changes || !only)), [all, only]);
  return (
    <main className="talk">
      <Top>
        <button type="button" className="title" onClick={() => go({ at: "settings", part: "connectors" })}>
          <ChevronLeft size={17} className="turns" />
          {t("connector.back")}
        </button>
      </Top>
      <div className="settings">
        <div className="column">
          <h1>{t("activity.title")}</h1>
          <p className="soft">{t("activity.why")}</p>
          {all && all.length > 0 && (
            <fieldset className="switch">
              <legend className="hidden">{t("activity.show")}</legend>
              {([false, true] as const).map((value) => (
                <label key={String(value)}>
                  <input type="radio" name="only" checked={only === value} onChange={() => setOnly(value)} />
                  <span>{t(value ? "activity.changes" : "activity.all")}</span>
                </label>
              ))}
            </fieldset>
          )}
          {all && !days.length && (
            <p className="aside">{t(all.length ? "activity.no_changes" : "activity.none")}</p>
          )}
          {days.map(([day, inside]) => (
            <section key={day}>
              <h2>{day}</h2>
              <ul className="activity">
                {inside.map((one) => (
                  <Row key={one.id} one={one} />
                ))}
              </ul>
            </section>
          ))}
          {more && (
            <button type="button" className="button" onClick={earlier}>
              {t("activity.earlier")}
            </button>
          )}
        </div>
      </div>
    </main>
  );
}

const STATES: Record<ActionState, Word> = {
  asking: "activity.asking",
  running: "activity.running",
  done: "activity.done",
  refused: "activity.refused",
  unsure: "activity.unsure",
  not_sent: "activity.not_sent",
  no: "activity.no",
  dropped: "activity.dropped",
  stopped: "activity.stopped",
};

function Row({ one }: { one: Activity }) {
  const [open, setOpen] = useState(false);
  const own = isOwn(one);
  const input = own ? ownInput(one) : one.input;
  const meant = own ? undefined : one.meant;
  const sent = inOneLine(input, meant);
  const time = new Intl.DateTimeFormat(language(), { hour: "numeric", minute: "2-digit" });
  return (
    <li data-state={one.state}>
      <button type="button" className="line-button" onClick={() => setOpen(!open)} aria-expanded={open}>
        {one.changes ? <PencilLine size={17} /> : <Search size={17} />}
        <span className="two">
          <span className="one" dir="auto">
            {titleOfTool(one)}
            {sent && (
              <small>
                {t("value.comma")}
                {sent}
              </small>
            )}
          </span>
          <small>
            <bdi>{one.where}</bdi>. {t(STATES[one.state])}
          </small>
        </span>
        <time dateTime={new Date(one.created * 1000).toISOString()}>
          {time.format(new Date(one.created * 1000))}
        </time>
      </button>
      {open && (
        <div className="unfolded">
          {(sent || !own) && <Values input={input} meant={meant} />}
          {one.chat && (
            <button
              type="button"
              className="link"
              onClick={() => {
                if (one.message) seeking.set({ chat: one.chat as string, message: one.message, marks: [] });
                go({ at: "chat", chat: one.chat });
              }}
            >
              {t("activity.open_chat", { title: one.chat_title || t("chat.untitled") })}
            </button>
          )}
        </div>
      )}
    </li>
  );
}

function byDay(all: Activity[]): [string, Activity[]][] {
  const name = new Intl.DateTimeFormat(language(), {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  });
  const days = new Map<string, Activity[]>();
  for (const one of all) {
    const day = name.format(new Date(one.created * 1000));
    const inside = days.get(day);
    if (inside) inside.push(one);
    else days.set(day, [one]);
  }
  return [...days];
}
