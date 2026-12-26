import {
  CalendarClock,
  CornerDownLeft,
  FileText,
  Folder,
  FolderPlus,
  History,
  ListChecks,
  MessageSquare,
  MessageSquareDashed,
  MessageSquareText,
  MonitorSmartphone,
  Moon,
  NotebookText,
  Palette as Paint,
  Pause,
  Play,
  Plug,
  Plus,
  Search,
  Settings,
  SquarePen,
  Sun,
  SunMoon,
  Sunrise,
  TextCursorInput,
} from "lucide-react";
import { Dialog } from "radix-ui";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { goTemporary, goTo, hasLocal, titleOf } from "../side/Sidebar";
import * as actions from "../state/actions";
import { adding, attempt, connecting, finding, founding, seeking, seekingLine } from "../state/page";
import { go } from "../state/route";
import { get, useHere, useKnown } from "../state/store";
import { type Found as Answer, type Mode, type Pieces, STYLES } from "../state/types";
import { simple, t, type Word, when } from "../words";

type Group = "actions" | "chats" | "projects" | "main" | "files" | "messages";
type Found = {
  key: string;
  name: string;
  icon: ReactNode;
  run: () => void;
  group: Group;
  /** The same as the name, or a line from a text, with what was searched for. */
  pieces?: Pieces;
  /** Where a line comes from. */
  from?: [place: string, more: string];
};

const MOST = 30;

/** Finds everything by any of its words: actions, chats, what was said, files, projects and the main file. */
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
  const known = useKnown((known) => known.chats);
  const chats = useMemo(() => known.filter((chat) => !chat.today && !chat.temporary), [known]);
  const loaded = useKnown((known) => known.loaded);
  const paused = useKnown((known) => known.local.paused);
  const local = useKnown(hasLocal);
  const connectors = useKnown((known) => known.connectors);
  const here = useHere();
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
        key: "temporary",
        group: "actions",
        name: t("temporary.new"),
        icon: <MessageSquareDashed size={17} />,
        run: () => goTemporary(true),
      },
      {
        key: "today",
        group: "actions",
        name: t("today.title"),
        icon: <Sunrise size={17} />,
        run: () => go({ at: "today" }),
      },
      {
        key: "main",
        group: "actions",
        name: t("main.title"),
        icon: <NotebookText size={17} />,
        run: () => go({ at: "main" }),
      },
      {
        key: "new-project",
        group: "actions",
        name: t("project.new"),
        icon: <FolderPlus size={17} />,
        run: () => founding.set({ chat: null }),
      },
      {
        key: "all-chats",
        group: "actions",
        name: t("chats.title"),
        icon: <ListChecks size={17} />,
        run: () => go({ at: "chats" }),
      },
      {
        key: "settings",
        group: "actions",
        name: t("side.settings"),
        icon: <Settings size={17} />,
        run: () => go({ at: "settings" }),
      },
      {
        key: "scheduled",
        group: "actions",
        name: t("schedule.title"),
        icon: <CalendarClock size={17} />,
        run: () => go({ at: "settings", part: "scheduled" }),
      },
      ...(here
        ? [
            {
              key: "add-model",
              group: "actions" as const,
              name: t("add.title"),
              icon: <Plus size={17} />,
              run: () => adding.set("choose"),
            },
            {
              key: "add-connector",
              group: "actions" as const,
              name: t("connect.title"),
              icon: <Plus size={17} />,
              run: () => connecting.set({ id: null }),
            },
          ]
        : []),
      {
        key: "prompts",
        group: "actions",
        name: t("prompts.title"),
        icon: <TextCursorInput size={17} />,
        run: () => go({ at: "settings", part: "prompts" }),
      },
      {
        key: "devices",
        group: "actions",
        name: t("devices.title"),
        icon: <MonitorSmartphone size={17} />,
        run: () => go({ at: "settings", part: "devices" }),
      },
      ...connectors.map(
        (one): Found => ({
          key: one.id,
          group: "actions",
          name: `${t("settings.connectors")}: ${one.name}`,
          icon: <Plug size={17} />,
          run: () => go({ at: "connector", connector: one.id }),
        }),
      ),
      {
        key: "activity",
        group: "actions",
        name: t("activity.title"),
        icon: <History size={17} />,
        run: () => go({ at: "activity" }),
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
    ],
    [local, paused, connectors, here],
  );
  const { answer, asked, failed } = useAnswer(text);
  const found = useMemo(() => {
    const words = simple(text).split(/\s+/).filter(Boolean);
    if (!words.length)
      return [
        ...chats
          .filter((chat) => !chat.archived)
          .slice(0, 8)
          .map((chat) => ofChat(chat.id, titleOf(chat))),
        ...all.filter((one) => ["new", "main", "settings"].includes(one.key)),
      ];
    const actions = all.filter((one) => words.every((word) => simple(one.name).includes(word)));
    return [...actions.slice(0, 8), ...(answer ? lines(answer) : [])];
  }, [all, chats, text, answer]);

  const chosen = Math.min(at, found.length - 1);
  useEffect(() => {
    list.current?.querySelector(`[data-index="${chosen}"]`)?.scrollIntoView({ block: "nearest" });
  }, [chosen]);
  const run = (one: Found | undefined) => {
    if (!one) return;
    finding.set(false);
    one.run();
  };
  // Fast fingers press Enter before the answer is there. It then counts for what they wrote, not for older results.
  const [entered, setEntered] = useState(false);
  const current = asked === text.trim();
  const enter = () => {
    if (current || at > 0 || found[0]?.group === "actions") run(found[chosen]);
    else setEntered(true);
  };
  // biome-ignore lint/correctness/useExhaustiveDependencies: only the arriving answer matters
  useEffect(() => {
    if (!entered || !current) return;
    setEntered(false);
    run(found[0]);
  }, [entered, current]);
  return (
    <>
      <div className="ask">
        <Search size={18} />
        <input
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            setAt(0);
            setEntered(false);
          }}
          onKeyDown={(event) => {
            const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
            if (step && found.length) {
              event.preventDefault();
              setAt((chosen + step + found.length) % found.length);
            }
            if (event.key === "Enter" && !event.nativeEvent.isComposing) {
              event.preventDefault();
              enter();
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
              <span className="two">
                <bdi className="one" dir="auto">
                  {one.pieces ? <Marked pieces={one.pieces} /> : one.name}
                </bdi>
                {one.from && (
                  <small className="one">
                    <bdi>{one.from[0]}</bdi>
                    {t("value.comma")}
                    {one.from[1]}
                  </small>
                )}
              </span>
              <CornerDownLeft size={15} className="enter" />
            </div>
          </div>
        ))}
        {failed && loaded && current && (
          <p className="none" role="alert">
            {t("find.failed")}
          </p>
        )}
        {!found.length && !failed && loaded && current && (
          <p className="none">{t("find.nothing", { text: text.trim() })}</p>
        )}
      </div>
    </>
  );
}

const Marked = ({ pieces }: { pieces: Pieces }) =>
  pieces.map(([text, hit], index) => (hit ? <mark key={index}>{text}</mark> : text));

const whole = (pieces: Pieces) => pieces.map(([text]) => text).join("");

const ofChat = (id: string, name: string, pieces?: Pieces): Found => {
  const chat = get().chats.find((one) => one.id === id);
  return {
    key: id,
    group: "chats",
    name,
    icon: <MessageSquare size={17} />,
    run: () => goTo(id),
    ...(pieces ? { pieces } : {}),
    ...(chat?.archived ? { from: [t("chats.archive"), when(chat.updated)] } : {}),
  };
};

async function toMessage(message: string, marks: string[] = []) {
  const shown = await attempt(actions.reveal(message));
  if (!shown) return;
  goTo(shown.chat);
  seeking.set({ chat: shown.chat, message, marks });
}

/** What the engine found, as lines of the list. */
function lines(answer: Answer): Found[] {
  return [
    ...answer.chats.slice(0, 6).map((one) => ofChat(one.id, whole(one.pieces), one.pieces)),
    ...answer.projects.map(
      (one): Found => ({
        key: one.id,
        group: "projects",
        name: whole(one.pieces),
        pieces: one.pieces,
        icon: <Folder size={17} />,
        run: () => go({ at: "project", project: one.id }),
      }),
    ),
    ...answer.main.map(
      (one, index): Found => ({
        key: `main-${index}`,
        group: "main",
        name: whole(one.pieces),
        pieces: one.pieces,
        icon: <NotebookText size={17} />,
        run: () => {
          seekingLine.set(whole(one.pieces).replace(/^…|…$/g, "").trim());
          go({ at: "main" });
        },
      }),
    ),
    ...answer.files.map(
      (one): Found => ({
        key: one.file,
        group: "files",
        name: whole(one.pieces),
        pieces: one.pieces,
        from: [one.name, one.title || t("chat.untitled")],
        icon: <FileText size={17} />,
        run: () => (one.project ? go({ at: "project", project: one.project }) : toMessage(one.message ?? "")),
      }),
    ),
    ...answer.messages.slice(0, MOST).map(
      (one): Found => ({
        key: one.id,
        group: "messages",
        name: whole(one.pieces),
        pieces: one.pieces,
        from: [one.title || t("chat.untitled"), when(one.when)],
        icon: <MessageSquareText size={17} />,
        run: () => toMessage(one.id, one.marks),
      }),
    ),
  ];
}

type Answered = { answer: Answer | null; asked: string; failed: boolean };

/** Asks the engine while somebody types. What was found last stays until there is something newer. */
function useAnswer(text: string): Answered {
  const [state, setState] = useState<Answered>({ answer: null, asked: "", failed: false });
  const latest = useRef("");
  const busy = useRef(false);
  useEffect(() => {
    latest.current = text.trim();
    if (busy.current) return;
    // One question at a time, and then the next one for what stands there by now.
    const ask = async () => {
      busy.current = true;
      for (let asked = ""; asked !== latest.current; ) {
        asked = latest.current;
        const answer = asked ? await actions.search(asked).catch(() => null) : null;
        setState({ answer, asked, failed: Boolean(asked) && !answer });
      }
      busy.current = false;
    };
    if (latest.current) void ask();
    else setState({ answer: null, asked: "", failed: false });
  }, [text]);
  return state;
}
