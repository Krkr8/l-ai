import { ChevronDown, Trash2 } from "lucide-react";
import { type FormEvent, type RefObject, useEffect, useId, useRef, useState } from "react";
import { Toggle } from "../models/Picker";
import { Choice } from "../pieces/Choice";
import { Sheet, toFirstField } from "../pieces/Sheet";
import * as actions from "../state/actions";
import { useChoices } from "../state/models";
import { attempt, say, scheduling } from "../state/page";
import { go } from "../state/route";
import { get, useKnown } from "../state/store";
import type { Connector, Schedule, WhatToLookUp } from "../state/types";
import { showEnd } from "../talk/follow";
import { language, t, type Word } from "../words";
import { type Example, isReady, wishOf } from "./examples";
import { Lookup } from "./Lookup";
import { canBeAsked, whereItFits } from "./ScheduleList";
import { clock as inWords, readTime, week, weekday } from "./times";

type Draft = Omit<Schedule, "id" | "next">;

/** With a keyboard a time is quickest to type, in any way people write it. A phone has a wheel for it. */
const typed = matchMedia("(hover: hover) and (pointer: fine)");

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
  const id = shown?.id ?? null;
  const example = (shown?.example as Example | undefined) ?? null;
  const found = useKnown((known) => known.scheduled.find((one) => one.id === id));
  const [first, setFirst] = useState<{ for: typeof now; draft: Draft }>();
  useEffect(() => {
    if (now === null) return;
    if (now.kept) return setFirst({ for: now, draft: now.kept as Draft });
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
  const entered = useRef<Draft>(null);
  const close = () => {
    const kept = entered.current;
    scheduling.set(null);
    if (kept) say(t("schedule.not_saved"), () => scheduling.set({ ...now, kept }), t("schedule.go_on"));
  };
  const title = found?.name ?? (example ? t(`schedule.${example}`) : t("schedule.new"));
  return (
    <Sheet open={now !== null} close={close} title={title}>
      {first && first.for === shown && (
        <Form key={id ?? example} id={id} first={first.draft} entered={entered} kept={!!shown?.kept} />
      )}
    </Sheet>
  );
}

const HOURS = [1, 3, 6, 12, 24, 72];
const AHEAD = [0, 1, 7] as const;

type FormProps = {
  id: string | null;
  first: Draft;
  /** What was entered and isn't saved, for when the window is closed. */
  entered: RefObject<Draft | null>;
  /** It was closed once with something in it. */
  kept: boolean;
};

function Form({ id, first, entered, kept }: FormProps) {
  const [draft, setDraft] = useState(first);
  const [time, setTime] = useState(typed.matches ? inWords(first.time) : first.time);
  const [missing, setMissing] = useState<Word>();
  const [more, setMore] = useState(false);
  const base = useId();
  const choices = useChoices();
  const known = useKnown((known) => known.connectors);
  const connectors = known.filter(canBeAsked);
  const change = (values: Partial<Draft>) => setDraft((before) => ({ ...before, ...values }));
  const clock = readTime(time);
  const away = choices.find((one) => one.id === (draft.model ?? get().settings.model))?.model.away;
  const hidden = away
    ? connectors.filter((one) => one.local_only && draft.lookups.some((other) => other.connector === one.id))
    : [];

  const now = { ...draft, time: clock ?? first.time };
  const changed = kept || JSON.stringify(now) !== JSON.stringify(first);
  useEffect(() => {
    entered.current = changed ? now : null;
    return () => {
      entered.current = null;
    };
  });

  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    // It comes a moment after the window around it. An existing one is mostly opened to look at it.
    if (!id) toFirstField(form.current?.closest(".sheet"));
  }, [id]);

  const save = async () => {
    const lacks: [Word, string] | undefined = !draft.name.trim()
      ? ["schedule.missing_name", "input"]
      : !draft.days.length
        ? ["schedule.missing_days", ".days input"]
        : !clock
          ? ["schedule.missing_time", ".time input"]
          : !draft.wish.trim()
            ? ["schedule.missing_wish", "textarea"]
            : undefined;
    setMissing(lacks?.[0]);
    if (lacks) form.current?.querySelector<HTMLElement>(lacks[1])?.focus();
    if (lacks || !clock) return undefined;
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
    const sent = saved && (await attempt(actions.sendNow(saved)));
    if (!sent) return;
    showEnd(sent.chat);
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
    <form
      className="form scheduling"
      ref={form}
      onSubmit={submit}
      onChange={() => setMissing(undefined)}
      noValidate
    >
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
            <label key={day} data-tip={weekday(day)}>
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
            type={typed.matches ? "text" : "time"}
            value={time}
            autoComplete="off"
            aria-invalid={!clock || undefined}
            onChange={(event) => setTime(event.target.value)}
            onBlur={() => clock && setTime(typed.matches ? inWords(clock) : clock)}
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
            <Choice
              id={`${base}-ahead`}
              value={draft.ahead}
              options={AHEAD.map((one) => ({ value: one, name: t(`schedule.ahead_${one}`) }))}
              change={(ahead) => change({ ahead })}
            />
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
              <label htmlFor={`${base}-model`}>
                {t("schedule.model")}
                {isReady(draft.wish) && <small>{t("schedule.model_ready")}</small>}
              </label>
              <Choice
                id={`${base}-model`}
                value={draft.model ?? ""}
                options={[
                  { value: "", name: t("schedule.model_usual") },
                  ...(draft.model && !choices.some((one) => one.id === draft.model)
                    ? [{ value: draft.model, name: t("model.gone") }]
                    : []),
                  ...choices.map((one) => ({ value: one.id, name: one.model.label })),
                ]}
                change={(model) => change({ model: model || null })}
              />
            </div>
            <div className="setting">
              <label htmlFor={`${base}-useful`}>
                {t("schedule.useful")}
                <small>{t("schedule.useful_why")}</small>
              </label>
              <Choice
                id={`${base}-useful`}
                value={draft.useful}
                options={HOURS.map((one) => ({ value: one, name: hours(one) }))}
                change={(useful) => change({ useful })}
              />
            </div>
          </div>
        )}
      </div>

      <div className="buttons">
        {missing && (
          <p className="refused" role="alert">
            {t(missing, { time: inWords("07:30") })}
          </p>
        )}
        {id && (
          <button type="button" className="button danger" onClick={remove}>
            <Trash2 size={16} />
            {t("settings.remove")}
          </button>
        )}
        <span className="space" />
        <button type="button" className="button" onClick={sendNow}>
          {t("schedule.send_now")}
        </button>
        <button type="submit" className="button main">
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
