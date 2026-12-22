import { ArrowUpRight, SquarePen } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Notice, useLook } from "../App";
import { Tips } from "../pieces/Tips";
import * as actions from "../state/actions";
import { useKnown } from "../state/store";
import { Box } from "../talk/Box";
import { Conversation, type Handle } from "../talk/Conversation";
import { Announce } from "../talk/Message";
import { t } from "../words";

const TALKING = 540; // pixels, as soon as there is something to read
const FORGOTTEN = 10 * 60 * 1000; // after so long away it begins anew

/**
 * A small L-Ai over any other window. The window is open all the time and only hidden, so it comes at once. The
 * message box stays where it is and the answer opens below it. `clear`: the window around the card is see-through.
 */
export function Quick({ clear }: { clear: boolean }) {
  useLook();
  const [chat, setChat] = useState<string | null>(null);
  const loaded = useKnown((known) => known.loaded);
  const welcomed = useKnown((known) => known.settings.welcomed);
  const name = useKnown((known) => known.settings.name);
  const writing = useKnown((known) => known.chats.find((one) => one.id === chat)?.writing ?? false);
  const gone = useKnown((known) => chat !== null && !known.chats.some((one) => one.id === chat));
  const ready = useKnown((known) => known.settings.model !== null);
  const handle = useRef<Handle>(null);
  const left = useRef(0);
  const card = useSize(chat !== null);

  const focus = useCallback(() => card.current?.querySelector("textarea")?.focus(), [card]);
  useEffect(() => {
    document.documentElement.dataset.window = clear ? "clear" : "full";
  }, [clear]);
  useEffect(() => {
    const came = () => {
      if (left.current && Date.now() - left.current > FORGOTTEN) setChat(null);
      left.current = 0;
      focus();
    };
    const pressed = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      if (document.querySelector("[role=dialog], [role=menu]")) return;
      left.current = Date.now();
      // The window does it itself. This works at once, whatever the engine is busy with.
      if ("inDesktopApp" in window) location.href = "http://l-ai.invalid/hide";
      else void actions.desktop({ do: "hide" }).catch(() => {});
    };
    addEventListener("quick", came);
    addEventListener("keydown", pressed);
    return () => {
      removeEventListener("quick", came);
      removeEventListener("keydown", pressed);
    };
  }, [focus]);
  useEffect(() => {
    if (gone) setChat(null);
  }, [gone]);

  const open = (to: string) => void actions.desktop({ do: "open", to }).catch(() => {});
  if (loaded && (!welcomed || (!ready && !chat)))
    return (
      <main className="quick" ref={card}>
        <div className="quick-first">
          <p>{t(welcomed ? "quick.no_model" : "quick.first")}</p>
          <button
            type="button"
            className="button"
            onClick={() => open(welcomed ? "#/settings/models" : "#/")}
          >
            {t("quick.open")}
          </button>
        </div>
      </main>
    );
  return (
    <main className="quick" ref={card} data-talking={chat !== null || undefined}>
      <Box
        chat={chat}
        writing={writing}
        plain
        sent={(to) => {
          if (chat) handle.current?.toEnd();
          else setChat(to);
        }}
      />
      {chat && (
        <>
          <div className="stage">
            <Conversation key={chat} chat={chat} handle={handle} />
          </div>
          <footer>
            <button
              type="button"
              className="button"
              onClick={() => {
                setChat(null);
                focus();
              }}
            >
              <SquarePen size={15} />
              {t("side.new")}
            </button>
            <span className="space" />
            <button type="button" className="button" onClick={() => open(`#/chat/${chat}`)}>
              {t("quick.open")}
              <ArrowUpRight size={16} />
            </button>
          </footer>
        </>
      )}
      <Notice />
      <Announce writing={writing} name={name} />
      <Tips />
    </main>
  );
}

/** Tells the window how much room the card needs: that of the message box, or enough for a conversation. */
function useSize(talking: boolean) {
  const card = useRef<HTMLElement>(null);
  const size = useRef({ wanted: 0, told: 0, busy: false });
  useLayoutEffect(() => {
    // One after the other, so that an older wish never arrives last.
    const tell = async (height: number) => {
      const now = size.current;
      now.wanted = height;
      if (now.busy) return;
      now.busy = true;
      while (now.told !== now.wanted) {
        now.told = now.wanted;
        await actions.desktop({ do: "size", height: now.told }).catch(() => {});
      }
      now.busy = false;
    };
    if (talking) {
      void tell(TALKING);
      return;
    }
    const watcher = new ResizeObserver(([one]) => {
      const height = Math.ceil(one?.borderBoxSize[0]?.blockSize ?? 0);
      if (height) void tell(height);
    });
    if (card.current) watcher.observe(card.current);
    return () => watcher.disconnect();
  }, [talking]);
  return card;
}
