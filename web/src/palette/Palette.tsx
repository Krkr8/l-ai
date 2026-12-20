import {
  CornerDownLeft,
  MessageSquare,
  Moon,
  Palette as Paint,
  Pause,
  Play,
  Plus,
  Search,
  Settings,
  SquarePen,
  Sun,
  SunMoon,
} from "lucide-react";
import { Dialog } from "radix-ui";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { goTo, hasLocal, titleOf } from "../side/Sidebar";
import * as actions from "../state/actions";
import { adding, attempt, finding } from "../state/page";
import { go } from "../state/route";
import { useKnown } from "../state/store";
import { type Mode, STYLES } from "../state/types";
import { t, type Word } from "../words";

type Found = { key: string; name: string; icon: ReactNode; run: () => void; group: "actions" | "chats" };

const MOST = 30;
const simple = (text: string) => text.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();

/** Finds chats and actions by any words of their names. */
export function Palette() {
  const open = finding.use();
  return (
    <Dialog.Root open={open} onOpenChange={finding.set}>
      <Dialog.Portal>
        <Dialog.Overlay className="shade" />
        <Dialog.Content className="palette" aria-describedby={undefined}>
          <Dialog.Title className="hidden">{t("find.label")}</Dialog.Title>
          <Find />
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

const MODES: [Mode, Word, ReactNode][] = [
  ["light", "settings.light", <Sun key="light" size={17} />],
  ["dark", "settings.dark", <Moon key="dark" size={17} />],
  ["system", "settings.system", <SunMoon key="system" size={17} />],
];

function Find() {
  const [text, setText] = useState("");
  const [at, setAt] = useState(0);
  const chats = useKnown((known) => known.chats);
  const loaded = useKnown((known) => known.loaded);
  const paused = useKnown((known) => known.local.paused);
  const local = useKnown(hasLocal);
  const list = useRef<HTMLDivElement>(null);

  const all = useMemo<Found[]>(
    () => [
      {
        key: "new",
        group: "actions",
        name: t("side.new"),
        icon: <SquarePen size={17} />,
        run: () => goTo(null),
      },
      {
        key: "settings",
        group: "actions",
        name: t("side.settings"),
        icon: <Settings size={17} />,
        run: () => go({ at: "settings" }),
      },
      {
        key: "add-model",
        group: "actions",
        name: t("add.title"),
        icon: <Plus size={17} />,
        run: () => adding.set("choose"),
      },
      ...(local || paused
        ? [
            {
              key: "pause",
              group: "actions" as const,
              name: paused ? `${t("pause.paused")}: ${t("pause.resume")}` : t("pause.pause"),
              icon: paused ? <Play size={17} /> : <Pause size={17} />,
              run: () => attempt(actions.pauseAI(!paused)),
            },
          ]
        : []),
      ...MODES.map(
        ([mode, name, icon]): Found => ({
          key: mode,
          group: "actions",
          name: `${t("settings.mode")}: ${t(name)}`,
          icon,
          run: () => attempt(actions.changeSettings({ mode })),
        }),
      ),
      ...STYLES.map(
        (style): Found => ({
          key: style,
          group: "actions",
          name: t("find.style", { style: t(`style.${style}`) }),
          icon: <Paint size={17} />,
          run: () => attempt(actions.changeSettings({ style })),
        }),
      ),
      ...chats.map(
        (chat): Found => ({
          key: chat.id,
          group: "chats",
          name: titleOf(chat),
          icon: <MessageSquare size={17} />,
          run: () => goTo(chat.id),
        }),
      ),
    ],
    [chats, local, paused],
  );
  const found = useMemo(() => {
    const words = simple(text).split(/\s+/).filter(Boolean);
    const fits = words.length
      ? all.filter((one) => words.every((word) => simple(one.name).includes(word)))
      : all.filter((one) => one.group === "chats" || one.key === "new" || one.key === "settings");
    const order = words.length ? (["actions", "chats"] as const) : (["chats", "actions"] as const);
    const some = order.flatMap((group) =>
      fits.filter((one) => one.group === group).slice(0, words.length ? MOST : 8),
    );
    return some;
  }, [all, text]);

  const chosen = Math.min(at, found.length - 1);
  useEffect(() => {
    list.current?.querySelector(`[data-index="${chosen}"]`)?.scrollIntoView({ block: "nearest" });
  }, [chosen]);
  const run = (one: Found | undefined) => {
    if (!one) return;
    finding.set(false);
    one.run();
  };
  return (
    <>
      <div className="ask">
        <Search size={18} />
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
              setAt((chosen + step + found.length) % found.length);
            }
            if (event.key === "Enter" && !event.nativeEvent.isComposing) {
              event.preventDefault();
              run(found[chosen]);
            }
          }}
          placeholder={t("find.hint")}
          role="combobox"
          aria-expanded="true"
          aria-controls="found"
          aria-activedescendant={found[chosen] ? `found-${found[chosen].key}` : undefined}
          aria-label={t("find.label")}
          autoComplete="off"
          spellCheck={false}
          dir="auto"
        />
      </div>
      <div className="found" ref={list} id="found" role="listbox" aria-label={t("find.label")} tabIndex={-1}>
        {found.map((one, index) => (
          <div key={one.key} role="presentation">
            {one.group !== found[index - 1]?.group && <h3 role="presentation">{t(`find.${one.group}`)}</h3>}
            {/* biome-ignore lint/a11y/useKeyWithClickEvents lint/a11y/useFocusableInteractive: the field above has the keyboard */}
            <div
              role="option"
              id={`found-${one.key}`}
              data-index={index}
              aria-selected={index === chosen}
              onPointerMove={() => index !== chosen && setAt(index)}
              onClick={() => run(one)}
            >
              {one.icon}
              <span>
                <bdi className="one" dir="auto">
                  {one.name}
                </bdi>
              </span>
              <CornerDownLeft size={15} className="enter" />
            </div>
          </div>
        ))}
        {!found.length && loaded && <p className="none">{t("find.nothing", { text })}</p>}
      </div>
    </>
  );
}
