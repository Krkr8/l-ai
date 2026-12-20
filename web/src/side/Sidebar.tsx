import {
  Ellipsis,
  Pause,
  Pencil,
  Pin,
  PinOff,
  Play,
  Search,
  Settings,
  SquarePen,
  Trash2,
  X,
} from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { memo, type ReactNode, useRef, useState } from "react";
import { FetchingEntry } from "../models/Fetching";
import { Mark } from "../pieces/Mark";
import * as actions from "../state/actions";
import { attempt, drawer, finding, renaming, say } from "../state/page";
import { go, route } from "../state/route";
import { type Known, load, useKnown } from "../state/store";
import type { Chat } from "../state/types";
import { t } from "../words";

export const titleOf = (chat: Chat | undefined) => chat?.title || t("chat.untitled");

export function goTo(chat: string | null) {
  go({ at: "chat", chat });
  drawer.set(false);
}

export function Sidebar() {
  const chats = useKnown((known) => known.chats);
  const loaded = useKnown((known) => known.loaded);
  const here = route.use();
  const open = drawer.use();
  const current = here.at === "chat" ? here.chat : null;
  const pinned = chats.filter((chat) => chat.pinned);
  const others = chats.filter((chat) => !chat.pinned);
  return (
    <>
      {/* biome-ignore lint/a11y/noStaticElementInteractions lint/a11y/useKeyWithClickEvents: Escape and the button inside do the same */}
      <div className="veil" data-on={open || undefined} onClick={() => drawer.set(false)} />
      <nav className="side" aria-label={t("side.label")} data-open={open || undefined}>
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
          on={here.at === "chat" && !here.chat}
          onClick={() => goTo(null)}
          keys="Ctrl ⇧ O"
        >
          {t("side.new")}
        </Entry>
        <Entry icon={<Search size={17} />} onClick={() => finding.set(true)} keys="Ctrl K">
          {t("side.search")}
        </Entry>
        <div className="list">
          {pinned.length > 0 && <Group name={t("side.pinned")} chats={pinned} current={current} />}
          {others.length > 0 && <Group name={t("side.chats")} chats={others} current={current} />}
          {loaded && !chats.length && <p className="none">{t("side.none")}</p>}
        </div>
        <FetchingEntry onClick={() => drawer.set(false)} />
        <PauseEntry />
        <Entry
          icon={<Settings size={17} />}
          on={here.at === "settings"}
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
      title={t("settings.pause_why")}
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

type EntryProps = { icon: ReactNode; on?: boolean; keys?: string; onClick: () => void; children: ReactNode };

const Entry = ({ icon, on, keys, onClick, children }: EntryProps) => (
  <button type="button" className="entry" aria-current={on ? "page" : undefined} onClick={onClick}>
    {icon}
    <span>{children}</span>
    {keys && <kbd>{keys}</kbd>}
  </button>
);

const Group = ({ name, chats, current }: { name: string; chats: Chat[]; current: string | null }) => (
  <section>
    <h2>{name}</h2>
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
        <Name chat={chat} at="side" />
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
      {chat.writing && <i className="busy" role="img" aria-label={t("side.writing")} />}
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
          <DropdownMenu.Item className="danger" onSelect={() => remove(chat.id)}>
            <Trash2 size={16} />
            {t("chat.delete")}
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

async function remove(chat: string) {
  if (!(await attempt(actions.deleteChat(chat)))) return;
  const here = route.get();
  if (here.at === "chat" && here.chat === chat) go({ at: "chat", chat: null }, true);
  say(t("chat.deleted"), async () => {
    if (await attempt(actions.restoreChat(chat))) goTo(chat);
  });
}

export function Name({ chat, at }: { chat: Chat; at: Place }) {
  const save = (value: string) => {
    if (renaming.get() !== `${at} ${chat.id}`) return;
    renaming.set(null);
    const title = value.trim();
    if (title && title !== chat.title) void attempt(actions.changeChat(chat.id, { title }));
  };
  return (
    <input
      className="name"
      defaultValue={titleOf(chat)}
      aria-label={t("chat.name")}
      maxLength={200}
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
