import { Bell, CalendarClock, Plus } from "lucide-react";
import { useId } from "react";
import { Toggle } from "../models/Picker";
import * as actions from "../state/actions";
import { attempt, say, scheduling } from "../state/page";
import { get, useKnown } from "../state/store";
import type { Connector, Schedule, WhatToLookUp } from "../state/types";
import { t } from "../words";
import { EXAMPLES, type Example, wishOf } from "./examples";
import { clock, daysInWords, nextTime } from "./times";

type Row = Pick<Schedule, "name" | "days" | "time" | "on" | "next" | "lookups"> & {
  id: string | null;
  example: string | null;
};

/** The messages that come by themselves, with examples that nobody has switched on yet. */
export function ScheduleList() {
  const scheduled = useKnown((known) => known.scheduled);
  // The examples keep their places when one is switched on. What the person made stands below, by its time.
  const examples = EXAMPLES.map(
    (one): Row =>
      scheduled.find((other) => other.example === one) ?? {
        ...wishOf(one),
        id: null,
        lookups: [],
        next: null,
        on: false,
      },
  );
  const rows = [...examples, ...scheduled.filter((one) => !examples.includes(one))];
  return (
    <>
      <ul className="rows schedules">
        {rows.map((row, index) => (
          <ScheduleRow key={index < examples.length ? row.example : row.id} row={row} />
        ))}
      </ul>
      <div className="buttons">
        <button type="button" className="button" onClick={() => scheduling.set({})}>
          <Plus size={16} />
          {t("schedule.new")}
        </button>
      </div>
    </>
  );
}

function ScheduleRow({ row }: { row: Row }) {
  const id = useId();
  const there = useKnown((known) => known.connectors);
  const names = (ones: WhatToLookUp[]) => ones.map((one) => one.name).join(t("value.comma"));
  const known = (one: WhatToLookUp) => there.find((other) => other.id === one.connector);
  const where = names(row.lookups.filter((one) => known(one)?.on));
  const off = names(row.lookups.filter((one) => known(one)?.on === false));
  const waits = names(row.lookups.filter((one) => known(one)?.on && known(one)?.state === "unseen"));
  const ended = names(row.lookups.filter((one) => known(one)?.on && known(one)?.state === "sign_in"));
  const lost = names(row.lookups.filter((one) => !known(one)));
  return (
    <li data-off={!row.on || undefined}>
      <button
        type="button"
        onClick={() => scheduling.set(row.id ? { id: row.id } : { example: row.example as string })}
      >
        <CalendarClock size={19} />
        <span className="two">
          <span className="one" id={id} dir="auto">
            {row.name}
          </span>
          <small>
            {t("schedule.at", { day: daysInWords(row.days), time: clock(row.time) })}
            {row.next && `. ${t("schedule.next", { when: nextTime(row.next) })}`}
            {row.on && where && `. ${t("schedule.looks_in", { names: where })}`}
          </small>
          {row.on && row.example && !row.lookups.length && (
            <small className="careful">{t("schedule.looks_nowhere_yet")}</small>
          )}
          {row.on && off && <small>{t("schedule.looks_off", { names: off })}</small>}
          {row.on && waits && (
            <small className="careful">{t("schedule.looks_unseen", { names: waits })}</small>
          )}
          {row.on && ended && (
            <small className="careful">{t("schedule.looks_sign_in", { names: ended })}</small>
          )}
          {row.on && lost && (
            <small className="careful">{t("schedule.looks_nowhere", { names: lost })}</small>
          )}
        </span>
      </button>
      <Toggle id={`${id}-on`} label={id} on={row.on} change={(on) => turn(row, on)} />
    </li>
  );
}

async function turn(row: Row, on: boolean) {
  if (row.id) return attempt(actions.changeSchedule(row.id, { on }));
  const wish = wishOf(row.example as Example);
  const lookups = await attempt(whereItFits(wish.ahead));
  if (!lookups) return;
  // With nothing to look up, the person should see what it is about first.
  if (!lookups.length) return scheduling.set({ example: wish.example });
  if (await attempt(actions.addSchedule({ ...wish, lookups })))
    say(t("schedule.is_on", { name: wish.name, names: lookups.map((one) => one.name).join(", ") }));
}

/** Of L-Ai's own tools, only the calendar knows about days. */
export const canBeAsked = (one: Connector) => !one.built_in || (one.built_in === "calendar" && !!one.link);

/** The connectors that have a tool for what is due on a day. */
export async function whereItFits(ahead: number): Promise<WhatToLookUp[]> {
  const ready = get().connectors.filter(
    (one) => one.on && one.state === "ready" && !one.mail && canBeAsked(one),
  );
  const found = await Promise.all(ready.map((one) => actions.previewLookup(one.id, ahead).catch(() => null)));
  return ready
    .filter((_, at) => found[at]?.tool)
    .map((one) => ({ connector: one.id, name: one.name, tool: null, values: null }));
}

/** In the settings. */
export function Schedules() {
  const id = useId();
  const on = useKnown((known) => known.settings.notify);
  return (
    <section id="scheduled">
      <h2>{t("schedule.title")}</h2>
      <p className="soft">{t("schedule.why")}</p>
      <ScheduleList />
      <div className="setting">
        <label htmlFor={id}>
          <span className="with-icon">
            <Bell size={16} />
            {t("schedule.notify")}
          </span>
          <small>{t("schedule.notify_why")}</small>
        </label>
        <Toggle id={id} on={on} change={(notify) => attempt(actions.changeSettings({ notify }))} />
      </div>
    </section>
  );
}
