import { ChevronDown, Trash2 } from "lucide-react";
import { type FormEvent, useEffect, useId, useState } from "react";
import { Toggle } from "../models/Picker";
import { Sheet } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { useChoices } from "../state/models";
import { attempt, say, scheduling } from "../state/page";
import { go } from "../state/route";
import { get, useKnown } from "../state/store";
import type { Connector, Schedule, WhatToLookUp } from "../state/types";
import { language, t } from "../words";
import { type Example, wishOf } from "./examples";
import { Lookup } from "./Lookup";
import { whereItFits } from "./ScheduleList";
import { readTime, week, weekday } from "./times";

type Draft = Omit<Schedule, "id" | "next">;

const FRESH: Draft = {
  name: "",
  days: [0, 1, 2, 3, 4, 5, 6],
  time: "08:00",
  wish: "",
  lookups: [],
  ahead: 0,
  model: null,
  useful: 6,
  on: true,
  example: null,
};

/** The window for making and changing a scheduled message. */
export function Scheduling() {
  const now = scheduling.use();
  const [shown, setShown] = useState(now);
  if (now !== null && now !== shown) setShown(now);
  const id = shown && "id" in shown ? (shown.id as string) : null;
  const example = shown && "example" in shown ? (shown.example as Example) : null;
  const found = useKnown((known) => known.scheduled.find((one) => one.id === id));
  const [first, setFirst] = useState<{ for: typeof now; draft: Draft }>();
  useEffect(() => {
    if (now === null) return;
    const saved = get().scheduled.find((one) => one.id === id);
    if (saved) {
      const { id: _, next: __, ...draft } = saved;
      return setFirst({ for: now, draft });
    }
    if (id) return scheduling.set(null);
    const draft = example ? { ...FRESH, ...wishOf(example) } : FRESH;
    let here = true;
    const set = (lookups: WhatToLookUp[]) => here && setFirst({ for: now, draft: { ...draft, lookups } });
    void whereItFits(draft.ahead).then(set, () => set([]));
    return () => {
      here = false;
    };
  }, [now, id, example]);
  const title = found?.name ?? (example ? t(`schedule.${example}`) : t("schedule.new"));
  return (
    <Sheet open={now !== null} close={() => scheduling.set(null)} title={title}>
      {first && first.for === shown && <Form key={id ?? example} id={id} first={first.draft} />}
    </Sheet>
  );
}

const HOURS = [1, 3, 6, 12, 24, 72];
const AHEAD = [0, 1, 7] as const;

function Form({ id, first }: { id: string | null; first: Draft }) {
  const [draft, setDraft] = useState(first);
  const [time, setTime] = useState(first.time);
  const [more, setMore] = useState(false);
  const base = useId();
  const choices = useChoices();
  const connectors = useKnown((known) => known.connectors);
  const change = (values: Partial<Draft>) => setDraft((before) => ({ ...before, ...values }));
  const clock = readTime(time);
  const fine = draft.name.trim() && draft.days.length > 0 && draft.wish.trim() && clock;
  const away = choices.find((one) => one.id === (draft.model ?? get().settings.model))?.model.away;
  const hidden = away
    ? connectors.filter((one) => one.local_only && draft.lookups.some((other) => other.connector === one.id))
    : [];

  const save = async () => {
    if (!fine) return undefined;
    const wish = { ...draft, name: draft.name.trim(), time: clock };
    const { example, ...others } = wish;
    if (!id) return (await attempt(actions.addSchedule(wish)))?.id;
    return (await attempt(actions.changeSchedule(id, others))) ? id : undefined;
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (await save()) scheduling.set(null);
  };
  const sendNow = async () => {
    const saved = await save();
    if (!saved || !(await attempt(actions.sendNow(saved)))) return;
    scheduling.set(null);
    go({ at: "today" });
  };
  const remove = async () => {
    if (!id || !(await attempt(actions.removeSchedule(id)))) return;
    scheduling.set(null);
    say(t("settings.removed", { name: first.name }), () => void attempt(actions.addSchedule(first)));
  };
  const turn = (connector: Connector | WhatToLookUp, on: boolean) => {
    const one = "connector" in connector ? connector.connector : connector.id;
    const others = draft.lookups.filter((other) => other.connector !== one);
    change({
      lookups: on ? [...others, { connector: one, name: connector.name, tool: null, values: null }] : others,
    });
  };
  const gone = draft.lookups.filter((one) => !connectors.some((other) => other.id === one.connector));

  return (
    <form className="form scheduling" onSubmit={submit}>
      <label className="line">
        <span>{t("schedule.name")}</span>
        <input
          className="input"
          value={draft.name}
          maxLength={60}
          dir="auto"
          placeholder={t("schedule.name_hint")}
          onChange={(event) => change({ name: event.target.value })}
        />
      </label>
      <div className="at">
        <fieldset className="days">
          <legend>{t("schedule.days")}</legend>
          {week().map((day) => (
            <label key={day} title={weekday(day)}>
              <input
                type="checkbox"
                checked={draft.days.includes(day)}
                aria-label={weekday(day)}
                onChange={(event) =>
                  change({
                    days: event.target.checked
                      ? [...draft.days, day].sort()
                      : draft.days.filter((one) => one !== day),
                  })
                }
              />
              <span aria-hidden="true">{weekday(day, language().startsWith("ar") ? "narrow" : "short")}</span>
            </label>
          ))}
        </fieldset>
        <label className="line time">
          <span>{t("schedule.time")}</span>
          <input
            className="input"
            type="time"
            value={time}
            required
            aria-invalid={!clock || undefined}
            onChange={(event) => setTime(event.target.value)}
            onBlur={() => clock && setTime(clock)}
          />
        </label>
      </div>
      <label className="line">
        <span>{t("schedule.wish")}</span>
        <textarea
          className="input tall"
          value={draft.wish}
          maxLength={2000}
          rows={3}
          dir="auto"
          placeholder={t("schedule.wish_hint")}
          onChange={(event) => change({ wish: event.target.value })}
        />
      </label>

      <section className="from">
        <h3>{t("schedule.from")}</h3>
        {!connectors.length && !gone.length && (
          <p className="soft">
            {t("schedule.no_connectors")}{" "}
            <button
              type="button"
              className="link"
              onClick={() => {
                scheduling.set(null);
                go({ at: "settings", part: "connectors" });
              }}
            >
              {t("settings.connectors")}
            </button>
          </p>
        )}
        {connectors.map((one) => {
          const chosen = draft.lookups.find((other) => other.connector === one.id);
          return (
            <div key={one.id} className="source">
              <div className="setting">
                <label htmlFor={`${base}-${one.id}`}>
                  <bdi>{one.name}</bdi>
                </label>
                <Toggle id={`${base}-${one.id}`} on={!!chosen} change={(on) => turn(one, on)} />
              </div>
              {chosen && (
                <Lookup
                  connector={one}
                  ahead={draft.ahead}
                  chosen={chosen}
                  change={(values) =>
                    change({
                      lookups: draft.lookups.map((other) =>
                        other.connector === one.id ? { ...other, ...values } : other,
                      ),
                    })
                  }
                />
              )}
            </div>
          );
        })}
        {gone.map((one) => (
          <div key={one.connector} className="setting">
            <label htmlFor={`${base}-${one.connector}`}>
              <bdi>{one.name}</bdi>
              <small>{t("schedule.trouble_removed", { name: one.name })}</small>
            </label>
            <Toggle id={`${base}-${one.connector}`} on change={() => turn(one, false)} />
          </div>
        ))}
        {hidden.length > 0 && (
          <p className="soft">
            {t("schedule.stays_here", { names: hidden.map((one) => one.name).join(", ") })}
          </p>
        )}
        {draft.lookups.length > 0 && (
          <div className="setting">
            <label htmlFor={`${base}-ahead`}>{t("schedule.ahead")}</label>
            <select
              id={`${base}-ahead`}
              className="select"
              value={draft.ahead}
              onChange={(event) => change({ ahead: Number(event.target.value) as Draft["ahead"] })}
            >
              {AHEAD.map((one) => (
                <option key={one} value={one}>
                  {t(`schedule.ahead_${one}`)}
                </option>
              ))}
            </select>
          </div>
        )}
      </section>

      <div className="unfolds">
        <button
          type="button"
          className="quiet"
          aria-expanded={more}
          aria-controls={`${base}-more`}
          onClick={() => setMore(!more)}
        >
          {t("schedule.more")}
          <ChevronDown size={15} />
        </button>
        {more && (
          <div id={`${base}-more`} className="unfolded">
            <div className="setting">
              <label htmlFor={`${base}-model`}>{t("schedule.model")}</label>
              <select
                id={`${base}-model`}
                className="select"
                value={draft.model ?? ""}
                onChange={(event) => change({ model: event.target.value || null })}
              >
                <option value="">{t("schedule.model_usual")}</option>
                {draft.model && !choices.some((one) => one.id === draft.model) && (
                  <option value={draft.model}>{t("model.gone")}</option>
                )}
                {choices.map((one) => (
                  <option key={one.id} value={one.id}>
                    {one.model.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="setting">
              <label htmlFor={`${base}-useful`}>
                {t("schedule.useful")}
                <small>{t("schedule.useful_why")}</small>
              </label>
              <select
                id={`${base}-useful`}
                className="select"
                value={draft.useful}
                onChange={(event) => change({ useful: Number(event.target.value) })}
              >
                {HOURS.map((one) => (
                  <option key={one} value={one}>
                    {hours(one)}
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}
      </div>

      <div className="buttons">
        {id && (
          <button type="button" className="button danger" onClick={remove}>
            <Trash2 size={16} />
            {t("settings.remove")}
          </button>
        )}
        <span className="space" />
        <button type="button" className="button" disabled={!fine} onClick={sendNow}>
          {t("schedule.send_now")}
        </button>
        <button type="submit" className="button main" disabled={!fine}>
          {t("schedule.save")}
        </button>
      </div>
    </form>
  );
}

const hours = (count: number) =>
  count === 1
    ? t("settings.rest_hour")
    : count === 72
      ? t("schedule.days_3")
      : t("schedule.hours", { count });
