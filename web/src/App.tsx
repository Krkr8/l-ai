import { ChevronDown, Folder, MessageSquareDashed, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { AllChats } from "./chats/AllChats";
import { DeletedPage } from "./chats/DeletedPage";
import { ActivityPage } from "./connectors/ActivityPage";
import { Connect } from "./connectors/Connect";
import { ConnectorPage } from "./connectors/ConnectorPage";
import { Add } from "./models/Add";
import { AddToMain } from "./notes/AddToMain";
import { MainPage } from "./notes/MainPage";
import { Palette } from "./palette/Palette";
import { keepFocus } from "./pieces/focus";
import { Mark } from "./pieces/Mark";
import { tellColours } from "./pieces/phone";
import { Reminded } from "./pieces/Reminded";
import { Tips } from "./pieces/Tips";
import { Founding } from "./projects/Founding";
import { ProjectPage } from "./projects/ProjectPage";
import { PromptSheet } from "./prompts/Saved";
import { Damaged } from "./settings/Backup";
import { shortName } from "./settings/Devices";
import { SettingsPage } from "./settings/SettingsPage";
import { ChatMenu, ChatName, endTemporary, goTemporary, goTo, Sidebar, titleOf } from "./side/Sidebar";
import * as actions from "./state/actions";
import { attempt, drawer, finding, notice, renaming, say } from "./state/page";
import { go, route } from "./state/route";
import { get, useDesktop, useKnown } from "./state/store";
import { ZOOMS } from "./state/types";
import { Top } from "./Top";
import { Box } from "./talk/Box";
import { Conversation, type Handle } from "./talk/Conversation";
import { Announce, IconButton } from "./talk/Message";
import { Scheduling } from "./today/Scheduling";
import { TodayPage, TodayTop } from "./today/TodayPage";
import { Welcome } from "./welcome/Welcome";
import { speak, t } from "./words";

export function useLook() {
  const settings = useKnown((known) => known.settings);
  const loaded = useKnown((known) => known.loaded);
  useEffect(() => {
    const { dataset } = document.documentElement;
    if (!loaded) return; // the engine has sent the page in the right colours already
    dataset.style = settings.style;
    dataset.mode = settings.mode;
    const system = matchMedia("(prefers-color-scheme: dark)");
    // The colours change slowly. What counts is where they end.
    const tell = () => void setTimeout(tellColours, 400);
    tell();
    system.addEventListener("change", tell);
    return () => system.removeEventListener("change", tell);
  }, [settings.style, settings.mode, loaded]);
  useEffect(() => {
    if (loaded) void speak(settings.language);
  }, [settings.language, loaded]);
}

/** After an update the app says so, once. */
function useNewVersion() {
  const updated = useKnown((known) => known.loaded && known.desktop.updated);
  const mine = useDesktop();
  useEffect(() => {
    if (!updated || !mine) return;
    say(t("update.done", { version: get().window.version }));
    void actions.desktop({ do: "seen" }).catch(() => {});
  }, [updated, mine]);
}

export function App() {
  const here = route.use();
  const today = useKnown((known) => known.chats.find((one) => one.today)?.id);
  const settings = useKnown((known) => known.settings);
  const loaded = useKnown((known) => known.loaded);
  useLook();
  useNewVersion();
  useKeys();
  useNoStrayFiles();
  // biome-ignore lint/correctness/useExhaustiveDependencies: each time another page is shown
  useEffect(keepFocus, [here]);
  // At the very first start the usual page isn't shown even for a moment.
  if (!loaded && document.documentElement.dataset.first) return null;
  if (!settings.welcomed)
    return (
      <>
        <Welcome />
        <Add />
        <Damaged />
        <Notice />
        <Tips />
      </>
    );
  return (
    <div className="app">
      <button type="button" className="skip" onClick={skip}>
        {t("app.skip")}
      </button>
      <Sidebar />
      {here.at === "settings" ? (
        <main className="talk">
          <Top />
          <SettingsPage part={here.part} />
        </main>
      ) : here.at === "main" ? (
        <MainPage />
      ) : here.at === "project" ? (
        <ProjectPage id={here.project} />
      ) : here.at === "activity" ? (
        <ActivityPage />
      ) : here.at === "deleted" ? (
        <DeletedPage />
      ) : here.at === "chats" ? (
        <AllChats />
      ) : here.at === "connector" ? (
        <ConnectorPage id={here.connector} />
      ) : here.at === "today" || (here.chat && here.chat === today) ? (
        today ? (
          <Talk chat={today} today />
        ) : (
          <TodayPage />
        )
      ) : (
        <Talk chat={here.chat} temporary={here.temporary} />
      )}
      <Palette />
      <Add />
      <Connect />
      <Scheduling />
      <AddToMain />
      <Founding />
      <PromptSheet />
      <Damaged />
      <Reminded />
      <Notice />
      <Tips />
    </div>
  );
}

/** A window or a menu that is open. One that is just closing doesn't count: fast fingers are ahead of it. */
const busyWith = () =>
  document.querySelector(":is([role=dialog], [role=menu], .choice):not([data-state=closed])");

/** Selects what there is to read, not the names of all chats and buttons too. */
function everything(event: KeyboardEvent) {
  if (event.defaultPrevented || document.activeElement?.matches("input, textarea")) return;
  event.preventDefault();
  const page =
    document.querySelector("[role=dialog] .inside") ?? document.querySelector("main .conversation");
  if (page) getSelection()?.selectAllChildren(page);
}

const PAGES: Record<string, number> = { PageDown: 0.9, PageUp: -0.9, End: Infinity, Home: -Infinity };

/** Moves through the page with the keys, also when nothing in it has the focus or the message box is empty. */
function leaf(event: KeyboardEvent) {
  const at = document.activeElement;
  // A click on an entry of the sidebar leaves the focus there, and the page is what the keys are for.
  const idle =
    at === document.body ||
    at?.matches("main") ||
    (at?.closest(".side") && !at.matches("input")) ||
    (at?.matches(".box textarea") && !(at as HTMLTextAreaElement).value);
  if (!idle || event.defaultPrevented || busyWith()) return;
  const page = document.querySelector("main :is(.conversation, .settings, .paper, .project)");
  if (!page) return;
  event.preventDefault();
  const part = PAGES[event.key] ?? 0;
  const way = Number.isFinite(part) ? part * page.clientHeight : Math.sign(part) * page.scrollHeight;
  const chat = page.matches(".conversation");
  if (chat && part < 0) page.dispatchEvent(new Event("leafing-up")); // it follows its end, and would hold this back
  // Older messages that arrive on the way would stop a smooth movement.
  const still = chat || matchMedia("(prefers-reduced-motion: reduce)").matches;
  page.scrollBy({ top: way, behavior: still ? "auto" : "smooth" });
}

/** What the Tab key went to is seen whole. By itself, the web view shows only the first line of a text field. */
function reached() {
  document.activeElement
    ?.closest(".settings :is(button, input, select, textarea, a, summary)")
    ?.scrollIntoView({
      block: "nearest",
    });
}

function skip() {
  document.querySelector<HTMLElement>(".box textarea, .paper textarea, .settings input")?.focus();
}

/** A file that is dropped where nobody wants it must not open in the place of the app. */
function useNoStrayFiles() {
  useEffect(() => {
    const held = (event: DragEvent) => {
      if (event.defaultPrevented || !event.dataTransfer?.types.includes("Files")) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "none";
    };
    const dropped = (event: DragEvent) => {
      if (event.dataTransfer?.types.includes("Files")) event.preventDefault();
    };
    document.addEventListener("dragover", held);
    document.addEventListener("drop", dropped);
    return () => {
      document.removeEventListener("dragover", held);
      document.removeEventListener("drop", dropped);
    };
  }, []);
}

/** In a browser these keys are the browser's. The window of the desktop app has nobody else who listens to them. */
function zoomBy({ key, code }: KeyboardEvent): boolean {
  const step =
    "+=".includes(key) || code === "NumpadAdd" ? 1 : key === "-" || code === "NumpadSubtract" ? -1 : 0;
  const usual = code === "Digit0" || code === "Numpad0";
  if (!step && !usual) return false;
  const now = get().settings.zoom;
  const zoom = usual ? 100 : ZOOMS[ZOOMS.indexOf(now) + step];
  if (zoom && zoom !== now) void attempt(actions.changeSettings({ zoom }));
  return true;
}

function useKeys() {
  useEffect(() => {
    const pressed = (event: KeyboardEvent) => {
      if (!get().settings.welcomed) return;
      const control = event.ctrlKey || event.metaKey;
      // `code` is the place of the key, so this works with Arabic letters on the keyboard too.
      if (control && !event.shiftKey && !event.altKey && event.code === "KeyK") {
        event.preventDefault();
        if (finding.get() || !busyWith()) finding.set(!finding.get());
      } else if (control && event.shiftKey && event.code === "KeyO") {
        event.preventDefault();
        if (busyWith() && !finding.get()) return; // the page behind a window stays as it is
        finding.set(false);
        goTo(null);
      } else if (control && !event.shiftKey && !event.altKey && event.code === "KeyA") {
        everything(event);
      } else if ("inDesktopApp" in window && control && !event.altKey && zoomBy(event)) {
        event.preventDefault();
      } else if (event.key in PAGES && !control && !event.altKey && !event.shiftKey) {
        leaf(event);
      } else if (event.key === "Tab") {
        requestAnimationFrame(reached);
      } else if (event.key === "Escape" && !event.defaultPrevented) {
        const here = route.get();
        if (busyWith()) return;
        if (drawer.get()) drawer.set(false);
        else {
          const open = here.at === "chat" ? here.chat : get().chats.find((one) => one.today)?.id;
          if (open && (here.at === "chat" || here.at === "today")) void actions.stop(open).catch(() => {});
        }
      }
    };
    addEventListener("keydown", pressed);
    return () => removeEventListener("keydown", pressed);
  }, []);
}

async function keep(chat: string) {
  if (await attempt(actions.keepChat(chat))) say(t("temporary.kept"));
}

/** What is open, and the project it belongs to. */
function ChatTop({ chat, temporary }: { chat: string | null; temporary?: boolean | undefined }) {
  const found = useKnown((known) => known.chats.find((one) => one.id === chat));
  const project = useKnown((known) => known.projects.find((one) => one.id === found?.project));
  const [menu, setMenu] = useState(false);
  const name = renaming.use();
  if (!chat)
    return (
      <Top
        end={
          <IconButton
            label={t("temporary.new")}
            pressed={temporary ?? false}
            onClick={() => goTemporary(!temporary)}
          >
            <MessageSquareDashed size={19} />
          </IconButton>
        }
      />
    );
  if (found?.temporary)
    return (
      <Top
        end={
          <>
            <button
              type="button"
              className="button"
              onClick={() => keep(found.id)}
              data-tip={t("temporary.keep_why")}
            >
              {t("temporary.keep")}
            </button>
            <button
              type="button"
              className="button"
              onClick={() => endTemporary(found.id)}
              data-tip={t("temporary.end_why")}
            >
              <X size={16} />
              {t("temporary.end")}
            </button>
          </>
        }
      >
        <span className="title passing">
          <MessageSquareDashed size={16} />
          <span className="one">{t("temporary.title")}</span>
        </span>
      </Top>
    );
  return (
    <Top>
      {found && project && (
        <button
          type="button"
          className="title within"
          onClick={() => go({ at: "project", project: project.id })}
          aria-label={project.name}
          data-tip={project.name}
        >
          <Folder size={16} />
          <span className="one" dir="auto">
            {project.name}
          </span>
        </button>
      )}
      {found &&
        (name === `top ${found.id}` ? (
          <ChatName chat={found} at="top" />
        ) : (
          <ChatMenu chat={found} at="top" open={menu} setOpen={setMenu}>
            <button type="button" className="title">
              <span className="one" dir="auto">
                {titleOf(found)}
              </span>
              <ChevronDown size={15} />
            </button>
          </ChatMenu>
        ))}
      {found?.archived && <small className="soft">{t("chats.archive")}</small>}
    </Top>
  );
}

type TalkProps = { chat: string | null; today?: boolean; temporary?: boolean };

function Talk({ chat, today, temporary }: TalkProps) {
  const handle = useRef<Handle>(null);
  const writing = useKnown((known) => known.chats.find((one) => one.id === chat)?.writing ?? false);
  const name = useKnown((known) => known.settings.name);
  const bottom = useTravel(chat === null);
  return (
    <main className="talk" data-start={chat === null || undefined} id="talk">
      {today ? <TodayTop chat={chat} /> : <ChatTop chat={chat} temporary={temporary} />}
      {chat ? (
        <div className="stage">
          <Conversation key={chat} chat={chat} handle={handle} />
        </div>
      ) : (
        <div className="start">
          <Mark size={52} />
          <h1>{t(temporary ? "temporary.title" : "chat.start")}</h1>
          {temporary && <p>{t("temporary.why")}</p>}
        </div>
      )}
      <div className="bottom" ref={bottom}>
        <Connection />
        <Box
          chat={chat}
          temporary={temporary}
          writing={writing}
          sent={(to) => {
            if (chat) handle.current?.toEnd();
            else goTo(to);
          }}
        />
      </div>
      <Announce writing={writing} name={name} />
    </main>
  );
}

/** When a chat begins, the message box travels from the middle to its place at the bottom. */
function useTravel(start: boolean) {
  const box = useRef<HTMLDivElement>(null);
  const top = useRef<number>(undefined);
  const was = useRef(start);
  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return;
    const now = element.getBoundingClientRect().top;
    const before = top.current;
    if (
      was.current &&
      !start &&
      before !== undefined &&
      !matchMedia("(prefers-reduced-motion: reduce)").matches
    )
      element.animate([{ transform: `translateY(${before - now}px)` }, { transform: "none" }], {
        duration: 250,
        easing: "cubic-bezier(.2, .8, .2, 1)",
      });
    was.current = start;
    // Where it is when something happens next: read before React changes the page.
    const watcher = new ResizeObserver(() => {
      top.current = element.getBoundingClientRect().top;
    });
    watcher.observe(element);
    watcher.observe(document.documentElement);
    return () => watcher.disconnect();
  }, [start]);
  return box;
}

function Connection() {
  const connected = useKnown((known) => known.connected);
  const lost = useKnown((known) => known.lost);
  const there = useKnown((known) =>
    known.here ? "" : shortName(known.window.to ?? (known.remote.name || known.devices.name)),
  );
  const [late, setLate] = useState<"" | "late" | "away">("");
  useEffect(() => {
    if (connected) return setLate("");
    const after = (time: number) => Math.max(0, lost + time - Date.now());
    const timers = [
      setTimeout(() => setLate("late"), after(1500)),
      // At the computer itself, L-Ai is about to come back. Another one may be off.
      there && setTimeout(() => setLate("away"), after(8000)),
    ];
    return () => {
      for (const timer of timers) if (timer) clearTimeout(timer);
    };
  }, [connected, lost, there]);
  return (
    <div className="connection" role="status">
      {late && <p>{late === "away" ? t("app.away_there", { name: there }) : t("app.reconnecting")}</p>}
    </div>
  );
}

export function Notice() {
  const now = notice.use();
  return (
    <div className="notices" role="status">
      {now && (
        <div className="notice">
          <span>{now.text}</span>
          {now.undo && (
            <button
              type="button"
              onClick={() => {
                notice.set(null);
                now.undo?.();
              }}
            >
              {now.label ?? t("chat.undo")}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
