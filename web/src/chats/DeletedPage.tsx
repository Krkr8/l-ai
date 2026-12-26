import { ChevronLeft, Folder, MessageSquare, Trash2, Undo2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Sheet } from "../pieces/Sheet";
import { goTo } from "../side/Sidebar";
import * as actions from "../state/actions";
import { attempt, say } from "../state/page";
import { go } from "../state/route";
import { useKnown } from "../state/store";
import type { Deleted } from "../state/types";
import { Top } from "../Top";
import { t } from "../words";

/** What was deleted in the last days. It can be restored from here, or deleted for good. */
export function DeletedPage() {
  const [found, setFound] = useState<{ days: number; deleted: Deleted[] }>();
  /** What is about to go for good: one of them, or all. */
  const [sure, setSure] = useState<Deleted | "all" | null>(null);
  const look = useCallback(async () => {
    const now = await attempt(actions.deleted());
    if (now) setFound(now);
  }, []);
  // It may also happen on another device.
  const pulse = useKnown((known) => `${known.gone} ${known.chats.length} ${known.projects.length}`);
  // biome-ignore lint/correctness/useExhaustiveDependencies: see above
  useEffect(() => void look(), [pulse]);
  const nameOf = (one: Deleted) => one.name || t("chat.untitled");
  const restore = async (one: Deleted) => {
    const chat = one.kind === "chat";
    if (await attempt((chat ? actions.restoreChat : actions.restoreProject)(one.id)))
      say(
        t("deleted.restored", { name: nameOf(one) }),
        () => (chat ? goTo(one.id) : go({ at: "project", project: one.id })),
        t("deleted.show"),
      );
    await look();
  };
  const forget = async () => {
    if (!sure) return;
    setSure(null);
    await attempt(actions.forgetDeleted(sure === "all" ? undefined : sure.id));
    await look();
  };
  return (
    <main className="talk">
      <Top>
        <button type="button" className="title" onClick={() => go({ at: "settings", part: "chats" })}>
          <ChevronLeft size={17} className="turns" />
          {t("side.settings")}
        </button>
      </Top>
      <div className="settings">
        <div className="column">
          <h1>{t("deleted.title")}</h1>
          {found && <p className="soft">{t("deleted.why", { count: found.days })}</p>}
          {found && !found.deleted.length && (
            <p className="aside">{t("deleted.none", { count: found.days })}</p>
          )}
          {found && found.deleted.length > 0 && (
            <>
              <ul className="deleted">
                {found.deleted.map((one) => (
                  <li key={one.id}>
                    {one.kind === "chat" ? <MessageSquare size={17} /> : <Folder size={17} />}
                    <span className="two">
                      <span className="one" dir="auto">
                        {nameOf(one)}
                      </span>
                      <small>{t(`deleted.${one.kind}`, { count: one.left })}</small>
                    </span>
                    <button type="button" className="button" onClick={() => restore(one)}>
                      <Undo2 size={16} />
                      {t("deleted.restore")}
                    </button>
                    <button
                      type="button"
                      className="icon"
                      aria-label={t("deleted.forget_name", { name: nameOf(one) })}
                      data-tip={t("deleted.forget")}
                      onClick={() => setSure(one)}
                    >
                      <Trash2 size={17} />
                    </button>
                  </li>
                ))}
              </ul>
              <div className="buttons">
                <button type="button" className="button danger" onClick={() => setSure("all")}>
                  <Trash2 size={16} />
                  {t("deleted.forget_all")}
                </button>
              </div>
            </>
          )}
        </div>
      </div>
      <Sheet
        open={sure !== null}
        close={() => setSure(null)}
        title={sure && sure !== "all" ? t("deleted.sure", { name: nameOf(sure) }) : t("deleted.sure_all")}
      >
        <div className="form">
          <p>{t(sure !== "all" && sure?.kind === "project" ? "deleted.sure_project" : "deleted.sure_why")}</p>
          <div className="buttons">
            <button type="button" className="button" onClick={() => setSure(null)}>
              {t("message.cancel")}
            </button>
            <button type="button" className="button main" onClick={forget}>
              {t("deleted.forget")}
            </button>
          </div>
        </div>
      </Sheet>
    </main>
  );
}
