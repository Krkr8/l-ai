import { Check, ChevronDown, Cloud, Pin, RotateCcw, Search, Settings2 } from "lucide-react";
import { Popover, Switch } from "radix-ui";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import * as actions from "../state/actions";
import { type Choice, sourceName, useChoices, useChosen, useStandard } from "../state/models";
import { adding, attempt, freshModel, freshThink } from "../state/page";
import { go } from "../state/route";
import { useHere, useKnown } from "../state/store";
import { t } from "../words";

const keyboard = matchMedia("(hover: hover) and (pointer: fine)");
const simple = (text: string) => text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();

/** Shows the model of a chat, or of new chats, and lets the person choose another one. */
export function Picker({
  chat,
  project = null,
  plain = false,
}: {
  chat: string | null;
  project?: string | null;
  plain?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const chosen = useChosen(chat, project);
  const standard = useStandard();
  const { id, choice } = plain ? { id: standard?.id ?? chosen.id, choice: standard } : chosen;
  const any = useKnown((known) => known.sources.some((source) => source.models.length > 0));
  const here = useHere();
  const name = choice?.model.label ?? t(id ? "model.gone" : "model.choose");
  const button = useRef<HTMLButtonElement>(null);
  const inside = (
    <>
      {choice?.model.away && <Cloud size={15} className="away" />}
      <span className="one">{name}</span>
      <ChevronDown size={14} />
    </>
  );
  if (!any)
    return (
      <button
        type="button"
        className="picker-button"
        onClick={() => (here ? adding.set("choose") : go({ at: "settings", part: "models" }))}
      >
        {inside}
      </button>
    );
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button
          ref={button}
          type="button"
          className="picker-button"
          data-plain={plain || undefined}
          data-missing={!choice || undefined}
          aria-label={t(choice?.model.away ? "model.away_label" : "model.label", { name })}
        >
          {inside}
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          className="picker"
          align={plain ? "start" : "end"}
          sideOffset={8}
          collisionPadding={10}
          aria-label={t("model.choose")}
          onCloseAutoFocus={(event) => {
            // The next thing is to write. On a phone that would bring up the keyboard.
            const area = button.current?.closest(".box")?.querySelector("textarea");
            if (!area || !keyboard.matches) return;
            event.preventDefault();
            area.focus();
          }}
        >
          <List chat={chat} project={project} plain={plain} chosen={id} close={() => setOpen(false)} />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

type ListProps = {
  chat: string | null;
  project: string | null;
  plain: boolean;
  chosen: string | null;
  close: () => void;
};

function List({ chat, project, plain, chosen, close }: ListProps) {
  const choices = useChoices();
  const standard = useStandard();
  const [text, setText] = useState("");
  const found = useMemo(() => {
    const words = simple(text).split(/\s+/).filter(Boolean);
    return choices.filter((one) => {
      const name = simple(`${one.model.label} ${one.model.name} ${sourceName(one.source)}`);
      return words.every((word) => name.includes(word));
    });
  }, [choices, text]);
  const [at, setAt] = useState(() =>
    Math.max(
      0,
      choices.findIndex((one) => one.id === chosen),
    ),
  );
  const list = useRef<HTMLDivElement>(null);
  const base = useId();
  const now = Math.min(at, found.length - 1);
  useEffect(() => {
    // One frame later, because the window gets its height only then.
    const frame = requestAnimationFrame(() =>
      list.current?.querySelector(`[data-index="${now}"]`)?.scrollIntoView({ block: "nearest" }),
    );
    return () => cancelAnimationFrame(frame);
  }, [now]);
  const choose = (one: Choice | undefined) => {
    if (!one) return;
    close();
    if (chat) void attempt(actions.changeChat(chat, { model: one.id }));
    else if (project) void attempt(actions.changeProject(project, { model: one.id }));
    // Another model for one chat isn't a new habit: that is chosen below, or in Settings.
    else if (plain || !standard) void attempt(actions.changeSettings({ model: one.id }));
    else freshModel.set(one.id === standard.id ? null : one.id);
    // It gets ready while the question is written. When that fails, the answer says why.
    if (!plain && !project) actions.askSoon(one.id).catch(() => {});
  };
  return (
    <>
      <div className="ask">
        <Search size={16} />
        <input
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            setAt(0);
          }}
          onKeyDown={(event) => {
            const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
            if (step && found.length) {
              event.preventDefault();
              setAt((now + step + found.length) % found.length);
            }
            if (event.key === "Enter" && !event.nativeEvent.isComposing) {
              event.preventDefault();
              choose(found[now]);
            }
          }}
          placeholder={t("model.find")}
          aria-label={t("model.find")}
          role="combobox"
          aria-expanded="true"
          aria-controls={`${base}-list`}
          aria-activedescendant={found[now] ? `${base}-${now}` : undefined}
          autoComplete="off"
          spellCheck={false}
          dir="auto"
        />
      </div>
      <div
        className="found"
        ref={list}
        id={`${base}-list`}
        role="listbox"
        aria-label={t("model.choose")}
        tabIndex={-1}
      >
        {found.map((one, index) => (
          <div key={one.id} role="presentation">
            {one.source !== found[index - 1]?.source && (
              <h3 role="presentation">
                <span>{sourceName(one.source)}</span>
                {one.source.models.every((model) => model.away) && (
                  <span className="away">
                    <Cloud size={13} /> {t("model.leaves")}
                  </span>
                )}
              </h3>
            )}
            {/* biome-ignore lint/a11y/useKeyWithClickEvents lint/a11y/useFocusableInteractive: the field above has the keyboard */}
            <div
              role="option"
              id={`${base}-${index}`}
              data-index={index}
              data-now={index === now || undefined}
              aria-selected={one.id === chosen}
              onPointerMove={() => index !== now && setAt(index)}
              onClick={() => choose(one)}
            >
              <bdi className="one">{one.model.label}</bdi>
              {one.model.missing && <small>{t("model.missing")}</small>}
              {one.model.away && <Cloud size={15} className="away" aria-label={t("model.leaves")} />}
              {one.id === chosen && <Check size={16} />}
            </div>
          </div>
        ))}
        {!found.length && <p className="none">{t("model.nothing", { text })}</p>}
      </div>
      {project && <AsUsual project={project} close={close} />}
      {!plain && !project && <AsHabit chosen={chosen} close={close} />}
      {!plain && <Think chat={chat} project={project} />}
      {!plain && (
        <button
          type="button"
          className="manage"
          onClick={() => {
            close();
            go({ at: "settings", part: "models" });
          }}
        >
          <Settings2 size={16} />
          {t("model.manage")}
        </button>
      )}
    </>
  );
}

/** A project can have a model of its own, or the one of all other new chats. */
function AsUsual({ project, close }: { project: string; close: () => void }) {
  const own = useKnown((known) => known.projects.find((one) => one.id === project)?.model ?? null);
  const choice = useStandard();
  if (!own) return <p className="hint">{t("project.model_why")}</p>;
  return (
    <button
      type="button"
      className="manage"
      onClick={() => {
        close();
        void attempt(actions.changeProject(project, { model: null }));
      }}
    >
      <RotateCcw size={16} />
      <span className="one">{t("project.model_usual", { name: choice?.model.label ?? "" })}</span>
    </button>
  );
}

/** Makes the model of this new chat the one for all others. */
function AsHabit({ chosen, close }: { chosen: string | null; close: () => void }) {
  const standard = useStandard();
  if (!standard || !chosen || chosen === standard.id) return null;
  return (
    <button
      type="button"
      className="manage"
      onClick={() => {
        close();
        void attempt(actions.changeSettings({ model: chosen }).then(() => freshModel.set(null)));
      }}
    >
      <Pin size={16} />
      <span className="one">{t("model.for_all")}</span>
    </button>
  );
}

/** Only for models that can be told. */
function Think({ chat, project }: { chat: string | null; project: string | null }) {
  const { choice } = useChosen(chat, project);
  const fresh = freshThink.use();
  const own = useKnown((known) => known.chats.find((one) => one.id === chat)?.think ?? null);
  const id = useId();
  if (!choice?.model.thinks) return null;
  const on = (chat ? own : fresh) ?? choice.model.away;
  return (
    <label className="think" htmlFor={id}>
      <span>
        {t("model.think")}
        <small>{t("model.think_why")}</small>
      </span>
      <Toggle
        id={id}
        on={on}
        change={(value) =>
          chat ? attempt(actions.changeChat(chat, { think: value })) : freshThink.set(value)
        }
      />
    </label>
  );
}

type ToggleProps = { id: string; on: boolean; change: (on: boolean) => unknown; label?: string };

/** [label] is the id of what names it, when that isn't a label of its own. */
export const Toggle = ({ id, on, change, label }: ToggleProps) => (
  <Switch.Root id={id} className="toggle" checked={on} onCheckedChange={change} aria-labelledby={label}>
    <Switch.Thumb />
  </Switch.Root>
);
