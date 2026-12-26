import { Archive, ArchiveRestore, ChevronDown, Folder, FolderInput, Trash2, X } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { useMemo, useState } from "react";
import { Doing, goTo, titleOf } from "../side/Sidebar";
import * as actions from "../state/actions";
import { attempt, say } from "../state/page";
import { useKnown } from "../state/store";
import type { Chat } from "../state/types";
import { Top } from "../Top";
import { simple, t, when } from "../words";

const nobody: ReadonlySet<string> = new Set();

/** Every chat in one list, to archive, move or delete several of them at once. */
export function AllChats() {
  const all = useKnown((known) => known.chats);
  const loaded = useKnown((known) => known.loaded);
  const projects = useKnown((known) => known.projects);
  const [archived, setArchived] = useState(false);
  const [text, setText] = useState("");
  const [chosen, setChosen] = useState(nobody);
  const names = useMemo(() => new Map(projects.map((one) => [one.id, one.name])), [projects]);
  const placeOf = (chat: Chat) => names.get(chat.project ?? "") ?? "";
  const words = simple(text).split(/\s+/).filter(Boolean);
  const shown = all
    .filter((chat) => !chat.today && !chat.temporary && chat.archived === archived)
    .filter((chat) => {
      const there = simple(`${titleOf(chat)} ${placeOf(chat)}`);
      return words.every((word) => there.includes(word));
    })
    .sort((one, other) => other.updated - one.updated);
  // What can't be seen any more isn't changed either.
  const some = shown.filter((chat) => chosen.has(chat.id));
  const ids = some.map((chat) => chat.id);
  const turn = (id: string) => {
    const now = new Set(chosen);
    if (!now.delete(id)) now.add(id);
    setChosen(now);
  };

  const change = async (how: actions.ForSeveral, said: string, back: () => Promise<unknown>) => {
    if (!(await attempt(actions.changeChats(ids, how)))) return;
    setChosen(nobody);
    say(said, () => void attempt(back()));
  };
  const count = ids.length;
  const archive = () =>
    change({ archived: !archived }, t(archived ? "chats.back_many" : "chats.archived_many", { count }), () =>
      actions.changeChats(ids, { archived }),
    );
  const remove = () =>
    change({ deleted: true }, t("chats.deleted_many", { count }), () =>
      actions.changeChats(ids, { deleted: false }),
    );
  const move = (project: string | null) => {
    const before = new Map<string | null, string[]>();
    for (const chat of some) before.set(chat.project, [...(before.get(chat.project) ?? []), chat.id]);
    return change({ project }, t("chats.moved_many", { count }), () =>
      Promise.all([...before].map(([place, chats]) => actions.changeChats(chats, { project: place }))),
    );
  };

  return (
    <main className="talk">
      <Top />
      <div className="settings">
        <div className="column">
          <h1>{t("chats.title")}</h1>
          <div className="narrowing">
            <fieldset className="switch" aria-label={t("chats.which")}>
              {([false, true] as const).map((one) => (
                <label key={String(one)}>
                  <input
                    type="radio"
                    name="archived"
                    checked={archived === one}
                    onChange={() => {
                      setArchived(one);
                      setChosen(nobody);
                    }}
                  />
                  <span>{t(one ? "chats.archive" : "chats.open")}</span>
                </label>
              ))}
            </fieldset>
            <input
              className="input"
              type="search"
              value={text}
              onChange={(event) => setText(event.target.value)}
              placeholder={t("chats.filter")}
              aria-label={t("chats.filter")}
              dir="auto"
            />
          </div>
          {shown.length > 0 && (
            <>
              <div className="several">
                <label>
                  <input
                    type="checkbox"
                    checked={count === shown.length}
                    ref={(box) => {
                      if (box) box.indeterminate = count > 0 && count < shown.length;
                    }}
                    onChange={() => setChosen(count ? nobody : new Set(shown.map((chat) => chat.id)))}
                  />
                  {count ? t("chats.chosen", { count }) : t("chats.choose_all")}
                </label>
                <button type="button" className="button" disabled={!count} onClick={archive}>
                  {archived ? <ArchiveRestore size={16} /> : <Archive size={16} />}
                  {t(archived ? "chat.unarchive" : "chat.archive")}
                </button>
                {projects.length > 0 && (
                  <DropdownMenu.Root modal={false}>
                    <DropdownMenu.Trigger asChild>
                      <button type="button" className="button" disabled={!count}>
                        <FolderInput size={16} />
                        {t("chats.move")}
                        <ChevronDown size={15} />
                      </button>
                    </DropdownMenu.Trigger>
                    <DropdownMenu.Portal>
                      <DropdownMenu.Content className="menu" align="end" sideOffset={4} collisionPadding={8}>
                        {projects.map((project) => (
                          <DropdownMenu.Item key={project.id} onSelect={() => move(project.id)}>
                            <Folder size={16} />
                            <span className="one" dir="auto">
                              {project.name}
                            </span>
                          </DropdownMenu.Item>
                        ))}
                        {some.some((chat) => placeOf(chat)) && (
                          <DropdownMenu.Item onSelect={() => move(null)}>
                            <X size={16} />
                            {t("chat.move_out")}
                          </DropdownMenu.Item>
                        )}
                      </DropdownMenu.Content>
                    </DropdownMenu.Portal>
                  </DropdownMenu.Root>
                )}
                <button type="button" className="button danger" disabled={!count} onClick={remove}>
                  <Trash2 size={16} />
                  {t("chat.delete")}
                </button>
              </div>
              <ul className="rows many">
                {shown.map((chat) => (
                  <li key={chat.id}>
                    <label className="pick">
                      <input
                        type="checkbox"
                        checked={chosen.has(chat.id)}
                        onChange={() => turn(chat.id)}
                        aria-label={t("chats.choose", { title: titleOf(chat) })}
                      />
                    </label>
                    <button type="button" onClick={() => goTo(chat.id)}>
                      <span className="two">
                        <span className="one" dir="auto">
                          {titleOf(chat)}
                        </span>
                        {placeOf(chat) && (
                          <small className="one">
                            <bdi>{placeOf(chat)}</bdi>
                          </small>
                        )}
                      </span>
                      <Doing chat={chat} />
                      <small>{when(chat.updated)}</small>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
          {loaded && !shown.length && (
            <p className="aside">
              {words.length
                ? t("find.nothing", { text: text.trim() })
                : t(archived ? "chats.none_archived" : "side.none")}
            </p>
          )}
        </div>
      </div>
    </main>
  );
}
