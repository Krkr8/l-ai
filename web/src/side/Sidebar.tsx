import {
  Archive,
  ArchiveRestore,
  ArrowUpCircle,
  Check,
  ChevronDown,
  ChevronRight,
  Ellipsis,
  FileDown,
  Folder,
  FolderInput,
  ListChecks,
  NotebookText,
  Pause,
  Pencil,
  Pin,
  PinOff,
  Play,
  Plus,
  Search,
  Settings,
  SquarePen,
  Sunrise,
  Trash2,
  X,
} from "lucide-react";
import { DropdownMenu } from "radix-ui";
import {
  memo,
  type PointerEvent,
  type ReactNode,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { FetchingEntry } from "../models/Fetching";
import { Mark } from "../pieces/Mark";
import { pushAway } from "../pieces/phone";
import { keyName } from "../settings/keys";
import * as actions from "../state/actions";
import { attempt, drawer, finding, founding, renaming, say } from "../state/page";
import { go, route } from "../state/route";
import { get, type Known, load, useKnown } from "../state/store";
import type { Chat, Project } from "../state/types";
import { addressOf } from "../state/way";
import { moveDraft, TEMPORARY } from "../talk/drafts";
import { t } from "../words";

export const titleOf = (chat: Chat | undefined) => chat?.title || t("chat.untitled");

export function goTo(chat: string | null) {
  const today = chat && get().chats.find((one) => one.id === chat)?.today;
  go(today ? { at: "today" } : { at: "chat", chat });
  drawer.set(false);
  // On the start page already, nothing changes, but the button has the focus and the words would go nowhere.
  if (!chat) requestAnimationFrame(() => dispatchEvent(new Event("write-now")));
}

/** The start of a chat that isn't kept, or of a usual one again. What is written there goes along. */
export function goTemporary(on: boolean) {
  const here = route.get();
  if (here.at === "chat" && !here.chat && Boolean(here.temporary) !== on)
    moveDraft(on ? "" : TEMPORARY, on ? TEMPORARY : "");
  go({ at: "chat", chat: null, ...(on ? { temporary: true } : {}) });
}

/** A chat that isn't kept ends: nothing of it is left, so there is no way back. */
export async function endTemporary(chat: string) {
  if (!(await attempt(actions.deleteChat(chat)))) return;
  const here = route.get();
  if (here.at === "chat" && here.chat === chat) go({ at: "chat", chat: null }, true);
}

export function Sidebar() {
  const [chats, calm] = useCalm(useKnown((known) => known.chats));
  const loaded = useKnown((known) => known.loaded);
  const here = route.use();
  const open = drawer.use();
  const current = here.at === "chat" ? here.chat : null;
  const projects = useKnown((known) => known.projects);
  const nav = useRef<HTMLElement>(null);
  useEffect(() => (nav.current ? pushAway(nav.current, () => drawer.set(false)) : undefined), []);
  const archived = chats.some((chat) => chat.archived);
  const temporary = chats.filter((chat) => chat.temporary);
  const { pinned, others, inside } = useMemo(() => sorted(chats, projects), [chats, projects]);
  return (
    <>
      {/* biome-ignore lint/a11y/noStaticElementInteractions lint/a11y/useKeyWithClickEvents: Escape and the button inside do the same */}
      <div className="veil" data-on={open || undefined} onClick={() => drawer.set(false)} />
      <nav ref={nav} className="side" aria-label={t("side.label")} data-open={open || undefined}>
        <header>
          <Mark size={24} />
          <button
            type="button"
            className="icon narrow"
            onClick={() => drawer.set(false)}
            aria-label={t("side.close")}
          >
            <X size={19} />
          </button>
        </header>
        <Entry
          icon={<SquarePen size={17} />}
          on={here.at === "chat" && !here.chat && !here.temporary}
          onClick={() => goTo(null)}
          keys={`${keyName("Ctrl")} ⇧ O`}
        >
          {t("side.new")}
        </Entry>
        <Entry icon={<Search size={17} />} onClick={() => finding.set(true)} keys={`${keyName("Ctrl")} K`}>
          {t("side.search")}
        </Entry>
        <TodayEntry on={here.at === "today"} />
        <Entry
          icon={<NotebookText size={17} />}
          on={here.at === "main"}
          onClick={() => {
            go({ at: "main" });
            drawer.set(false);
          }}
        >
          {t("main.title")}
        </Entry>
        <div className="list" {...calm}>
          {temporary.length > 0 && (
            <section>
              <h2>{t("temporary.section")}</h2>
              <ul>
                {temporary.map((chat) => (
                  <li key={chat.id} className="chat" data-on={chat.id === current || undefined}>
                    <button
                      type="button"
                      className="open"
                      onClick={() => goTo(chat.id)}
                      aria-current={chat.id === current ? "page" : undefined}
                    >
                      <span className="one" dir="auto">
                        {titleOf(chat)}
                      </span>
                    </button>
                    <Doing chat={chat} />
                    <button
                      type="button"
                      className="icon always"
                      onClick={() => endTemporary(chat.id)}
                      aria-label={t("temporary.end_name", { title: titleOf(chat) })}
                      data-tip={t("temporary.end_why")}
                    >
                      <X size={17} />
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <section>
            <header>
              <h2>{t("side.projects")}</h2>
              <button
                type="button"
                className="icon"
                onClick={() => founding.set({ chat: null })}
                aria-label={t("project.new")}
                data-tip={t("project.new")}
              >
                <Plus size={16} />
              </button>
            </header>
            <ul>
              {projects.map((project) => (
                <ProjectRow
                  key={project.id}
                  project={project}
                  chats={inside.get(project.id) ?? none}
                  on={here.at === "project" && here.project === project.id}
                  current={current}
                />
              ))}
            </ul>
          </section>
          {pinned.length > 0 && <Group name={t("side.pinned")} chats={pinned} current={current} />}
          {(others.length > 0 || archived) && (
            <Group name={t("side.chats")} chats={others} current={current}>
              <button
                type="button"
                className="icon"
                onClick={() => {
                  go({ at: "chats" });
                  drawer.set(false);
                }}
                aria-label={t("chats.title")}
                data-tip={t("chats.tip")}
              >
                <ListChecks size={16} />
              </button>
            </Group>
          )}
          {loaded && !chats.some((chat) => !chat.today && !chat.temporary) && (
            <p className="none">{t("side.none")}</p>
          )}
        </div>
        <FetchingEntry onClick={() => drawer.set(false)} />
        <NewerEntry />
        <PauseEntry />
        <Entry
          icon={<Settings size={17} />}
          on={["settings", "connector", "activity", "deleted"].includes(here.at)}
          onClick={() => {
            go({ at: "settings" });
            drawer.set(false);
          }}
        >
          {t("side.settings")}
        </Entry>
      </nav>
    </>
  );
}

/** As long as the pointer is over the list, no chat moves away from under it. New ones come on top all the same. */
function useCalm(chats: Chat[]) {
  const [held, setHeld] = useState<string[] | null>(null);
  const shown = useMemo(() => {
    if (!held) return chats;
    const there = new Map(chats.map((one) => [one.id, one]));
    const before = held.flatMap((id) => there.get(id) ?? []);
    const known = new Set(held);
    return [...chats.filter((one) => !known.has(one.id)), ...before];
  }, [chats, held]);
  const calm = {
    onPointerEnter: (event: PointerEvent) =>
      event.pointerType === "mouse" && setHeld(chats.map((one) => one.id)),
    onPointerLeave: () => setHeld(null),
  };
  return [shown, calm] as const;
}

const none: Chat[] = [];

/** Pinned chats, those of each project, and the rest. A chat stands in one place only. */
function sorted(chats: Chat[], projects: Project[]) {
  const inside = new Map<string, Chat[]>(projects.map((one) => [one.id, []]));
  const pinned: Chat[] = [];
  const others: Chat[] = [];
  for (const chat of chats) {
    if (chat.today || chat.archived || chat.temporary) continue; // they have places of their own
    const group = chat.project ? inside.get(chat.project) : undefined;
    (chat.pinned ? pinned : (group ?? others)).push(chat);
  }
  return { pinned, others, inside };
}

const FOLDED = "l-ai folded projects";
const SOME = 5; // chats of a project that stand in the sidebar

function useFolded(id: string): [boolean, () => void] {
  const read = () => (localStorage.getItem(FOLDED) ?? "").split(" ").filter(Boolean);
  const [folded, setFolded] = useState(() => read().includes(id));
  const turn = () => {
    const others = read().filter((one) => one !== id);
    localStorage.setItem(FOLDED, (folded ? others : [...others, id]).join(" "));
    setFolded(!folded);
  };
  return [folded, turn];
}

type ProjectRowProps = { project: Project; chats: Chat[]; on: boolean; current: string | null };

const ProjectRow = memo(function ProjectRow({ project, chats, on, current }: ProjectRowProps) {
  const [menu, setMenu] = useState(false);
  const [folded, turn] = useFolded(project.id);
  if (renaming.use() === `side ${project.id}`)
    return (
      <li className="chat">
        <Name
          id={project.id}
          at="side"
          value={project.name}
          label={t("project.name")}
          save={(name) => actions.changeProject(project.id, { name })}
        />
      </li>
    );
  const open = () => {
    go({ at: "project", project: project.id });
    drawer.set(false);
  };
  return (
    <li>
      {/* biome-ignore lint/a11y/noStaticElementInteractions: the button inside opens the same menu */}
      <div
        className="chat project-row"
        data-on={on || undefined}
        onContextMenu={(event) => {
          event.preventDefault();
          setMenu(true);
        }}
      >
        <button
          type="button"
          className="icon fold"
          onClick={turn}
          disabled={!chats.length}
          aria-expanded={!folded && chats.length > 0}
          aria-label={t("project.fold", { name: project.name })}
        >
          <Folder size={17} />
          {folded ? <ChevronRight size={15} className="turns" /> : <ChevronDown size={15} />}
        </button>
        <button type="button" className="open" onClick={open} aria-current={on ? "page" : undefined}>
          <span className="one" dir="auto">
            {project.name}
          </span>
        </button>
        <ProjectMenu project={project} at="side" open={menu} setOpen={setMenu} />
      </div>
      {!folded && chats.length > 0 && (
        <ul className="inside">
          {chats.slice(0, SOME).map((chat) => (
            <Row key={chat.id} chat={chat} on={chat.id === current} />
          ))}
          {chats.length > SOME && (
            <li>
              <button type="button" className="all" onClick={open}>
                {t("project.all_chats", { count: chats.length })}
              </button>
            </li>
          )}
        </ul>
      )}
    </li>
  );
});

type ProjectMenuProps = Omit<MenuProps, "chat"> & { project: Project };

export function ProjectMenu({ project, at, open, setOpen, children }: ProjectMenuProps) {
  const rename = useRef(false);
  const remove = async () => {
    const here = route.get();
    if (!(await attempt(actions.deleteProject(project.id)))) return;
    if (here.at === "project" && here.project === project.id) go({ at: "chat", chat: null }, true);
    say(t("project.deleted"), () => void attempt(actions.restoreProject(project.id)));
  };
  return (
    <DropdownMenu.Root open={open} onOpenChange={setOpen} modal={false}>
      <DropdownMenu.Trigger asChild>
        {children ?? (
          <button type="button" className="icon" aria-label={t("chat.more", { title: project.name })}>
            <Ellipsis size={17} />
          </button>
        )}
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          className="menu"
          align="start"
          sideOffset={4}
          collisionPadding={8}
          onCloseAutoFocus={(event) => {
            if (!rename.current) return;
            rename.current = false;
            event.preventDefault();
            renaming.set(`${at} ${project.id}`);
          }}
        >
          <DropdownMenu.Item
            onSelect={() => {
              rename.current = true;
            }}
          >
            <Pencil size={16} />
            {t("chat.rename")}
          </DropdownMenu.Item>
          <DropdownMenu.Item className="danger" onSelect={remove}>
            <Trash2 size={16} />
            {t("chat.delete")}
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

/** Only when there is a newer version, and until it is there. */
function NewerEntry() {
  const version = useKnown((known) => known.desktop.update.version);
  if (!version) return null;
  return (
    <button
      type="button"
      className="entry newer-entry"
      onClick={() => {
        go({ at: "settings", part: "about" });
        drawer.set(false);
      }}
    >
      <ArrowUpCircle size={17} />
      <span>{t("update.entry", { version })}</span>
    </button>
  );
}

/** Only for people who have something on this computer to pause. */
function PauseEntry() {
  const paused = useKnown((known) => known.local.paused);
  const any = useKnown(hasLocal);
  if (!any && !paused) return null;
  return (
    <button
      type="button"
      className="entry"
      data-paused={paused || undefined}
      data-tip={t("settings.pause_why")}
      onClick={() => attempt(actions.pauseAI(!paused))}
    >
      {paused ? <Play size={17} /> : <Pause size={17} />}
      <span>{t(paused ? "pause.paused" : "pause.pause")}</span>
      {paused && <small>{t("pause.resume")}</small>}
    </button>
  );
}
export const hasLocal = (known: Known) =>
  known.sources.some((source) => source.models.some((model) => !model.away));

/** The chat that collects the scheduled messages, with a mark while there is something new in it. */
function TodayEntry({ on }: { on: boolean }) {
  const chat = useKnown((known) => known.chats.find((one) => one.today));
  const [seen, setSeen] = useState(() => Number(localStorage.getItem(SEEN) ?? 0));
  const updated = chat?.updated ?? 0;
  const visible = useSyncExternalStore(whenShown, () => document.visibilityState === "visible");
  useEffect(() => {
    if (!on || !visible || updated <= seen) return;
    localStorage.setItem(SEEN, String(updated));
    setSeen(updated);
  }, [on, visible, updated, seen]);
  const fresh = !on && updated > seen && !chat?.writing && !chat?.waiting;
  return (
    <Entry
      icon={<Sunrise size={17} />}
      on={on}
      onClick={() => {
        go({ at: "today" });
        drawer.set(false);
      }}
      end={
        fresh ? (
          <i className="fresh" role="img" aria-label={t("today.new")} data-tip={t("today.new")} />
        ) : (
          chat && <Doing chat={chat} />
        )
      }
    >
      {t("today.title")}
    </Entry>
  );
}
const SEEN = "l-ai today seen";
const whenShown = (listener: () => void) => {
  document.addEventListener("visibilitychange", listener);
  return () => document.removeEventListener("visibilitychange", listener);
};

type EntryProps = {
  icon: ReactNode;
  on?: boolean;
  keys?: string;
  end?: ReactNode;
  onClick: () => void;
  children: ReactNode;
};

const Entry = ({ icon, on, keys, end, onClick, children }: EntryProps) => (
  <button type="button" className="entry" aria-current={on ? "page" : undefined} onClick={onClick}>
    {icon}
    <span>{children}</span>
    {keys && <kbd>{keys}</kbd>}
    {end}
  </button>
);

type GroupProps = { name: string; chats: Chat[]; current: string | null; children?: ReactNode };

const Group = ({ name, chats, current, children }: GroupProps) => (
  <section>
    {children ? (
      <header>
        <h2>{name}</h2>
        {children}
      </header>
    ) : (
      <h2>{name}</h2>
    )}
    <ul>
      {chats.map((chat) => (
        <Row key={chat.id} chat={chat} on={chat.id === current} />
      ))}
    </ul>
  </section>
);

const Row = memo(function Row({ chat, on }: { chat: Chat; on: boolean }) {
  const [menu, setMenu] = useState(false);
  const name = renaming.use() === `side ${chat.id}`;
  // The menu is only made for a row somebody is on: there can be many rows.
  const [near, setNear] = useState(false);
  if (name)
    return (
      <li className="chat">
        <ChatName chat={chat} at="side" />
      </li>
    );
  return (
    <li
      className="chat"
      data-on={on || undefined}
      onPointerEnter={() => {
        setNear(true);
        void load(chat.id).catch(() => {});
      }}
      onFocus={() => setNear(true)}
      onContextMenu={(event) => {
        event.preventDefault();
        setNear(true);
        setMenu(true);
      }}
    >
      <button
        type="button"
        className="open"
        onClick={() => goTo(chat.id)}
        aria-current={on ? "page" : undefined}
      >
        <span className="one" dir="auto">
          {titleOf(chat)}
        </span>
      </button>
      <Doing chat={chat} />
      {near || on ? (
        <ChatMenu chat={chat} at="side" open={menu} setOpen={setMenu} />
      ) : (
        <button
          type="button"
          className="icon"
          aria-label={t("chat.more", { title: titleOf(chat) })}
          tabIndex={-1}
        >
          <Ellipsis size={17} />
        </button>
      )}
    </li>
  );
});

/** A chat in which something is being written, or something waits for the person. */
export const Doing = ({ chat }: { chat: Chat }) =>
  chat.waiting ? (
    <i className="waits" role="img" aria-label={t("side.waiting")} data-tip={t("side.waiting")} />
  ) : chat.writing ? (
    <i className="busy" role="img" aria-label={t("side.writing")} />
  ) : null;

type Place = "side" | "top";
type MenuProps = {
  chat: Chat;
  at: Place;
  open: boolean;
  setOpen: (open: boolean) => void;
  children?: ReactNode;
};

export function ChatMenu({ chat, at, open, setOpen, children }: MenuProps) {
  const rename = useRef(false);
  return (
    <DropdownMenu.Root open={open} onOpenChange={setOpen} modal={false}>
      <DropdownMenu.Trigger asChild>
        {children ?? (
          <button type="button" className="icon" aria-label={t("chat.more", { title: titleOf(chat) })}>
            <Ellipsis size={17} />
          </button>
        )}
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          className="menu"
          align="start"
          sideOffset={4}
          collisionPadding={8}
          onCloseAutoFocus={(event) => {
            if (!rename.current) return;
            rename.current = false;
            event.preventDefault();
            renaming.set(`${at} ${chat.id}`);
          }}
        >
          <DropdownMenu.Item
            onSelect={() => {
              rename.current = true;
            }}
          >
            <Pencil size={16} />
            {t("chat.rename")}
          </DropdownMenu.Item>
          <DropdownMenu.Item onSelect={() => attempt(actions.changeChat(chat.id, { pinned: !chat.pinned }))}>
            {chat.pinned ? <PinOff size={16} /> : <Pin size={16} />}
            {t(chat.pinned ? "chat.unpin" : "chat.pin")}
          </DropdownMenu.Item>
          <Move chat={chat} />
          <DropdownMenu.Item onSelect={() => archive(chat)}>
            {chat.archived ? <ArchiveRestore size={16} /> : <Archive size={16} />}
            {t(chat.archived ? "chat.unarchive" : "chat.archive")}
          </DropdownMenu.Item>
          <DropdownMenu.Item onSelect={() => saveChat(chat.id)}>
            <FileDown size={16} />
            {t("chat.save")}
          </DropdownMenu.Item>
          <DropdownMenu.Item className="danger" onSelect={() => remove(chat.id)}>
            <Trash2 size={16} />
            {t("chat.delete")}
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

/** Which project a chat belongs to. */
function Move({ chat }: { chat: Chat }) {
  const projects = useKnown((known) => known.projects);
  const now = projects.some((one) => one.id === chat.project) ? chat.project : null;
  const move = (project: string | null) => attempt(actions.changeChat(chat.id, { project }));
  return (
    <DropdownMenu.Sub>
      <DropdownMenu.SubTrigger>
        <FolderInput size={16} />
        {t("chat.move")}
        <ChevronRight size={15} className="turns more" />
      </DropdownMenu.SubTrigger>
      <DropdownMenu.Portal>
        <DropdownMenu.SubContent className="menu" sideOffset={6} alignOffset={-6} collisionPadding={8}>
          {projects.map((project) => (
            <DropdownMenu.Item key={project.id} onSelect={() => move(project.id)}>
              {project.id === now ? <Check size={16} /> : <Folder size={16} />}
              <span className="one" dir="auto">
                {project.name}
              </span>
            </DropdownMenu.Item>
          ))}
          <DropdownMenu.Item onSelect={() => founding.set({ chat: chat.id })}>
            <Plus size={16} />
            {t("project.new")}
          </DropdownMenu.Item>
          {now && (
            <DropdownMenu.Item onSelect={() => move(null)}>
              <X size={16} />
              {t("chat.move_out")}
            </DropdownMenu.Item>
          )}
        </DropdownMenu.SubContent>
      </DropdownMenu.Portal>
    </DropdownMenu.Sub>
  );
}

/** Here into the downloads of this computer, elsewhere the way the browser keeps files. */
async function saveChat(chat: string) {
  if (!get().here) {
    const href = await attempt(addressOf(actions.chatFile(chat)));
    const name = get().chats.find((one) => one.id === chat)?.title;
    // Over L-Ai's own way it is a copy without a name.
    const download = href?.startsWith("blob:") ? `${name || "L-Ai"}.md` : "";
    if (href) Object.assign(document.createElement("a"), { href, download }).click();
    return;
  }
  const saved = await attempt(actions.saveChat(chat));
  if (saved)
    say(
      t("chat.saved", { name: saved.name }),
      () => attempt(actions.showSaved(saved.path)),
      t("backup.show"),
    );
}

async function archive({ id, archived, pinned }: Chat) {
  if (!(await attempt(actions.changeChat(id, { archived: !archived })))) return;
  if (!archived)
    say(t("chat.archived"), () => void attempt(actions.changeChat(id, pinned ? { pinned } : { archived })));
}

async function remove(chat: string) {
  if (!(await attempt(actions.deleteChat(chat)))) return;
  const here = route.get();
  if (here.at === "chat" && here.chat === chat) go({ at: "chat", chat: null }, true);
  say(t("chat.deleted"), async () => {
    if (await attempt(actions.restoreChat(chat))) goTo(chat);
  });
}

export const ChatName = ({ chat, at }: { chat: Chat; at: Place }) => (
  <Name
    id={chat.id}
    at={at}
    value={titleOf(chat)}
    label={t("chat.name")}
    save={(title) => actions.changeChat(chat.id, { title })}
    most={200}
  />
);

type NameProps = {
  id: string;
  at: Place;
  value: string;
  label: string;
  save: (name: string) => Promise<unknown>;
  most?: number;
};

export function Name({ id, at, value, label, save: keep, most = 80 }: NameProps) {
  const save = (text: string) => {
    if (renaming.get() !== `${at} ${id}`) return;
    renaming.set(null);
    const name = text.trim();
    if (name && name !== value) void attempt(keep(name));
  };
  return (
    <input
      className="name"
      defaultValue={value}
      aria-label={label}
      maxLength={most}
      dir="auto"
      ref={(input) => {
        if (!input || document.activeElement === input) return;
        input.focus();
        input.select();
      }}
      onBlur={(event) => save(event.target.value)}
      onKeyDown={(event) => {
        if (event.key === "Enter" && !event.nativeEvent.isComposing) save(event.currentTarget.value);
        if (event.key === "Escape") renaming.set(null);
      }}
    />
  );
}
