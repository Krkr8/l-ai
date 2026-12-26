import { Check, ChevronDown, CircleAlert, CircleHelp, PencilLine, Search, Trash2, X } from "lucide-react";
import { Fragment, type MouseEvent, type ReactNode, useId, useMemo, useState } from "react";
import { meant } from "../pieces/click";
import * as actions from "../state/actions";
import { attempt, connecting } from "../state/page";
import { go } from "../state/route";
import { useHere, useKnown } from "../state/store";
import type { ActionData, ActionState, Part } from "../state/types";
import { Sent } from "../talk/Files";
import { t, type Word, when } from "../words";
import { isOwn, ownIcon, ownInput, ownOutcome, ownTitle, ownYes } from "./own";
import { day, inOneLine, label, labels, pieces, plain, seen } from "./values";

/** What was looked up or changed at a connector, or what waits for a yes. */
export function Action({ part }: { part: Part }) {
  const data = part.data as unknown as ActionData;
  return data.changes || data.why ? (
    <Card data={data} answer={part.text} />
  ) : (
    <Lookup data={data} answer={part.text} />
  );
}

export const titleOfTool = (one: { title: string; tool: string; connector?: string }) =>
  ownTitle(one) ?? (seen(one.title) || label(one.tool));

// --- looking something up: one line, with exactly what was sent

function Lookup({ data, answer }: { data: ActionData; answer: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const busy = data.state === "running";
  const input = isOwn(data) ? ownInput(data) : data.input;
  const sent = inOneLine(input);
  const what = busy ? "action.looking" : data.state === "done" ? "action.looked" : "action.tried";
  return (
    <div className="steps lookup" data-busy={busy || undefined} data-state={data.state}>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-controls={id}>
        <span className="one" dir="auto">
          <b>{t(what, { where: data.where })}</b> {titleOfTool(data)}
          {sent && `, ${sent}`}
        </span>
        <ChevronDown size={15} />
      </button>
      {!busy && data.state !== "done" && <p className="aside">{outcome(data)}</p>}
      <SignInAgain data={data} />
      {data.pictures && <Sent files={data.pictures} />}
      {open && (
        <div id={id} className="unfolded">
          {(sent || !isOwn(data)) && <Values input={input} />}
          {answer && <Answer text={answer} where={data.where} />}
        </div>
      )}
    </div>
  );
}

// --- changing something: a card that waits

const ICONS: Partial<Record<ActionState, ReactNode>> = {
  done: <Check size={16} />,
  refused: <CircleAlert size={16} />,
  unsure: <CircleHelp size={16} />,
  not_sent: <CircleAlert size={16} />,
  no: <X size={16} />,
  dropped: <X size={16} />,
  stopped: <X size={16} />,
};

function waiting(data: ActionData) {
  const { changes, removes } = data;
  if (isOwn(data) && !removes) return ownIcon(data, 16);
  const Icon = removes ? Trash2 : changes ? PencilLine : Search;
  return <Icon size={16} />;
}

function Card({ data, answer }: { data: ActionData; answer: string }) {
  const [busy, setBusy] = useState(false);
  const [chosen, setOpen] = useState<boolean>();
  const { state, where, changes, why } = data;
  // What it said about an error is the only hint whether something was changed.
  const open = chosen ?? data.problem === "said_error";
  const asking = state === "asking";
  const own = isOwn(data);
  const input = own ? ownInput(data) : data.input;
  const decide = async (yes: boolean, event: MouseEvent) => {
    if (!meant(event)) return;
    setBusy(true);
    await attempt(actions.answerAction(data.action, yes));
    setBusy(false);
  };
  return (
    <section
      className="suggestion action"
      data-state={state}
      data-tool={own ? data.tool : undefined}
      data-removes={data.removes || undefined}
      aria-label={t("action.label", { where, title: titleOfTool(data) })}
      onMouseDown={(event) => {
        // It would select whatever lies there now.
        if (event.detail > 1 && !(event.target as Element).closest(".text, .answer, time"))
          event.preventDefault();
      }}
    >
      <p className="question" role={asking ? undefined : "status"}>
        {ICONS[state] ?? waiting(data)}
        <span>{outcome(data)}</span>
      </p>
      {!ownOutcome(data) && <h3 dir="auto">{titleOfTool(data)}</h3>}
      {asking && data.about && !own && (
        <p className="soft about" dir="auto">
          {t("action.about", { where, text: seen(data.about) })}
        </p>
      )}
      {own ? (
        Object.keys(input).length > 0 && <Values input={input} strange={why?.words} />
      ) : (
        <Values input={input} meant={data.meant} strange={why?.words} />
      )}
      {asking && data.folder && <p className="soft">{t("own.goes_to", { folder: data.folder })}</p>}
      {data.pictures && <Sent files={data.pictures} />}
      {asking && why && (
        <p className={["unknown", "unnamed", "signs"].includes(why.what) ? "careful" : "soft"}>
          {t(`action.why_${why.what}`, { where, from: source(why.from) })}
        </p>
      )}
      {asking && data.again && (
        <p className="careful">{t("action.again", { when: when(data.again, true) })}</p>
      )}
      {asking && (
        <div className="buttons">
          <button
            type="button"
            className="button main"
            disabled={busy}
            onClick={(event) => decide(true, event)}
          >
            {t(
              ownYes(data) ??
                (data.removes ? "action.yes_remove" : changes ? "action.yes" : "action.yes_look"),
            )}
          </button>
          <button type="button" className="button" disabled={busy} onClick={(event) => decide(false, event)}>
            {t("action.no")}
          </button>
        </div>
      )}
      <SignInAgain data={data} />
      {answer && state !== "asking" && (
        <div className="steps">
          <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}>
            <span>{own ? t("own.answer") : t("action.answer", { where })}</span>
            <ChevronDown size={15} />
          </button>
          {open && <Answer text={answer} where={where} />}
        </div>
      )}
    </section>
  );
}

/** The name of a connector, or "a file". */
export const source = (name: string | undefined) => name || t("action.a_file");

/** How it stands, in words. */
function outcome(data: ActionData): string {
  const { state, where, changes, removes, problem } = data;
  const own = ownOutcome(data);
  if (own) return own;
  const what = changes ? "change" : "look";
  const words: Record<ActionState, Word> = {
    asking: removes ? "action.ask_remove" : `action.ask_${what}`,
    running: `action.running_${what}`,
    done: `action.done_${what}`,
    refused: `action.refused_${what}`,
    unsure: "action.unsure",
    not_sent: `action.not_sent_${what}`,
    no: `action.no_${what}`,
    dropped: `action.dropped_${what}`,
    stopped: "action.stopped",
  };
  const said = t(words[state], { where });
  const reason = problem && state !== "done" ? whyNot(problem, where) : "";
  return reason ? `${said} ${reason}` : said;
}

/** The reason for a problem with a connector, or nothing when there is none worth telling. */
export function whyNot(code: string, where: string): string {
  const known = [
    "unreachable",
    "slow",
    "sign_in",
    "sign_in_ended",
    "more_access",
    "sign_in_away",
    "removed",
    "switched_off",
    "tool_off",
    "tool_changed",
    "not_there",
    "broken",
    "said_error",
  ];
  return known.includes(code) ? t(`connector.why_${code}` as Word, { name: where }) : "";
}

const SIGN_IN = ["sign_in", "sign_in_ended", "more_access"];

function SignInAgain({ data }: { data: ActionData }) {
  const here = useHere();
  const there = useKnown((known) => known.connectors.find((one) => one.id === data.connector));
  const word = SIGN_IN.includes(data.problem ?? "")
    ? there?.state === "sign_in" && "connector.sign_in"
    : data.problem === "tool_changed" && there?.state === "unseen" && "connector.look_at_tools";
  if (!word) return null;
  if (!here) return <p>{t("devices.there")}</p>;
  const act = () =>
    word === "connector.sign_in" && there?.signed !== "token"
      ? connecting.set({ id: data.connector, at_once: true })
      : go({ at: "connector", connector: data.connector });
  return (
    <div className="buttons">
      <button type="button" className="button" onClick={act}>
        {t(word)}
      </button>
    </div>
  );
}

// --- values

type ValuesProps = {
  input: Record<string, unknown>;
  meant?: Record<string, string> | undefined;
  /** Words that the person should notice. */
  strange?: string[] | undefined;
};

/** Everything that is sent, one line for each value. Nothing is left out. */
export function Values({ input, meant = {}, strange }: ValuesProps) {
  const all = Object.entries(input);
  if (!all.length) return <p className="soft">{t("value.none")}</p>;
  // "Id" says nothing to a person who sees the title of the entry beside it.
  const names = labels(Object.keys(input)).map((label, at) => {
    const name = all[at]?.[0] ?? "";
    return /^ids?$/i.test(name) && meant[name] ? t("value.entry") : label;
  });
  return (
    <dl className="values">
      {all.map(([name, value], at) => (
        <div key={name}>
          <dt>{strange?.includes(name) ? <mark>{names[at]}</mark> : names[at]}</dt>
          <dd>
            {meant[name] ? (
              <span dir="auto">
                {seen(meant[name])} <small>({plain(value)})</small>
              </span>
            ) : (
              <Value value={value} strange={strange} />
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Value({ value, strange }: { value: unknown; strange?: string[] | undefined }) {
  // A list never looks like one text with commas in it.
  if (Array.isArray(value) && value.length) {
    const List = value.some((one) => typeof one === "object" && one !== null) ? "ol" : "ul";
    return (
      <List>
        {value.map((one, index) => (
          <li key={index}>
            <Value value={one} strange={strange} />
          </li>
        ))}
      </List>
    );
  }
  if (typeof value === "object" && value !== null && !Array.isArray(value))
    return <Values input={value as Record<string, unknown>} strange={strange} />;
  const raw = typeof value === "string" || typeof value === "number" ? String(value) : undefined;
  const cut = raw !== undefined && strange ? pieces(raw, strange) : [];
  if (raw !== undefined && day(raw)) {
    const date = <time dateTime={raw}>{plain(value)}</time>;
    return cut.length > 1 ? <mark>{date}</mark> : date;
  }
  return (
    <span className="text" dir="auto">
      {cut.length > 1
        ? cut.map((piece, index) =>
            index % 2 ? (
              <mark key={index}>{seen(piece)}</mark>
            ) : (
              <Fragment key={index}>{seen(piece)}</Fragment>
            ),
          )
        : plain(value)}
    </span>
  );
}

const MUCH = 30_000; // letters. More than that is shown as it came

/** What the connector said. It is only information, so nothing in it can be clicked. */
function Answer({ text, where }: { text: string; where: string }) {
  const said = useMemo(() => {
    if (text.length > MUCH) return undefined;
    try {
      const found: unknown = JSON.parse(text);
      return typeof found === "object" ? found : undefined;
    } catch {
      return undefined; // plain words
    }
  }, [text]);
  return (
    // biome-ignore lint/a11y/noNoninteractiveTabindex: long answers have to be scrolled with the keyboard too
    <section className="answer" aria-label={t("action.answer", { where })} tabIndex={0} dir="auto">
      {said === undefined ? seen(text) : <Value value={said} />}
    </section>
  );
}
