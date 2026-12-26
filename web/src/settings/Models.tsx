import { Cloud, Ellipsis, FileBox, KeyRound, ListChecks, Plus, Terminal, Trash2 } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { type ReactNode, useId, useState } from "react";
import { Choose, useComputer } from "../models/Add";
import { Fetching, useDownloads } from "../models/Fetching";
import { Files } from "../models/Files";
import { Picker, Toggle } from "../models/Picker";
import { Choice } from "../pieces/Choice";
import { Sheet } from "../pieces/Sheet";
import { hasLocal } from "../side/Sidebar";
import * as actions from "../state/actions";
import { Problem } from "../state/api";
import { adding, attempt, say } from "../state/page";
import { useHere, useKnown } from "../state/store";
import type { Local, Model, Settings, Source } from "../state/types";
import { problem, size, t, type Word } from "../words";
import { Usage } from "./Usage";

export function Models() {
  const sources = useKnown((known) => known.sources);
  const local = useKnown(hasLocal);
  const downloads = useDownloads();
  const here = useHere();
  return (
    <>
      <section id="models">
        <h2>{t("settings.models")}</h2>
        {sources.length > 0 && (
          <div className="setting">
            <span>{t("settings.default")}</span>
            <Picker chat={null} plain />
          </div>
        )}
        {!sources.length && !downloads.length && <p className="soft">{t("settings.models_none")}</p>}
        {downloads.map((one) => (
          <Fetching key={one.id} one={one} />
        ))}
        <ul className="sources">
          {sources.map((source) =>
            source.id === "here" ? (
              source.models.map((model) => <FileEntry key={model.name} model={model} />)
            ) : (
              <SourceEntry key={source.id} source={source} />
            ),
          )}
        </ul>
        {here ? (
          <button type="button" className="button" onClick={() => adding.set("choose")}>
            <Plus size={16} />
            {t("settings.models_add")}
          </button>
        ) : (
          <p className="soft">{t("devices.models_there")}</p>
        )}
      </section>
      {(local || downloads.length > 0) && <ThisComputer />}
      <Usage />
    </>
  );
}

// --- what there is

/** Without anything to do, there is no menu. */
type EntryProps = { icon: ReactNode; name: string; about: ReactNode; children: ReactNode };
const Entry = ({ icon, name, about, children }: EntryProps) => (
  <li>
    {icon}
    <div className="two">
      <bdi className="one">{name}</bdi>
      <small>{about}</small>
    </div>
    {children && (
      <DropdownMenu.Root modal={false}>
        <DropdownMenu.Trigger asChild>
          <button type="button" className="icon" aria-label={t("settings.more", { name })}>
            <Ellipsis size={18} />
          </button>
        </DropdownMenu.Trigger>
        <DropdownMenu.Portal>
          <DropdownMenu.Content className="menu" align="end" sideOffset={4} collisionPadding={8}>
            {children}
          </DropdownMenu.Content>
        </DropdownMenu.Portal>
      </DropdownMenu.Root>
    )}
  </li>
);

function FileEntry({ model }: { model: Model }) {
  const here = useHere();
  const remove = async (file: boolean) => {
    if (await attempt(actions.removeFile(model.name, file)))
      say(t("settings.removed", { name: model.label }));
  };
  return (
    <Entry
      icon={<FileBox size={19} />}
      name={model.label}
      about={
        <>
          {model.missing ? <b>{t("model.missing")}</b> : size(model.size ?? 0)} <bdi>{model.path}</bdi>
        </>
      }
    >
      {here && (
        <>
          <DropdownMenu.Item onSelect={() => remove(false)}>
            <Trash2 size={16} />
            {t("settings.remove")}
          </DropdownMenu.Item>
          {model.fetched && !model.missing && (
            <DropdownMenu.Item className="danger" onSelect={() => remove(true)}>
              <Trash2 size={16} />
              {t("settings.remove_file")}
            </DropdownMenu.Item>
          )}
        </>
      )}
    </Entry>
  );
}

function SourceEntry({ source }: { source: Source }) {
  const here = useHere();
  const [window, setWindow] = useState<"models" | "key" | null>(null);
  const [models, setModels] = useState<Model[]>([]);
  const away = source.models.length > 0 && source.models.every((one) => one.away);
  const choose = async () => {
    const found = await attempt(actions.available(source.id));
    if (!found) return;
    setModels(found.models);
    setWindow("models");
  };
  const count = source.models.length;
  return (
    <>
      <Entry
        icon={away ? <Cloud size={19} className="away" /> : <Terminal size={19} />}
        name={source.name}
        about={
          <>
            {count === 0
              ? t("settings.models_zero")
              : count === 1
                ? t("settings.models_one")
                : t("settings.models_count", { count })}
            {away && `. ${t("model.leaves")}.`}
          </>
        }
      >
        <DropdownMenu.Item onSelect={choose}>
          <ListChecks size={16} />
          {t("settings.choose_models")}
        </DropdownMenu.Item>
        {here && (source.has_key || source.kind === "address" || source.kind === "lmstudio") && (
          <DropdownMenu.Item onSelect={() => setWindow("key")}>
            <KeyRound size={16} />
            {t("settings.change_key")}
          </DropdownMenu.Item>
        )}
        {here && (
          <DropdownMenu.Item
            className="danger"
            onSelect={async () => {
              if (await attempt(actions.removeSource(source.id)))
                say(t("settings.removed", { name: source.name }));
            }}
          >
            <Trash2 size={16} />
            {t("settings.remove")}
          </DropdownMenu.Item>
        )}
      </Entry>
      <Sheet
        open={window !== null}
        close={() => setWindow(null)}
        title={window === "key" ? t("settings.change_key") : source.name}
      >
        {window === "models" && <Choose source={source} models={models} done={() => setWindow(null)} />}
        {window === "key" && <NewKey source={source} done={() => setWindow(null)} />}
      </Sheet>
    </>
  );
}

function NewKey({ source, done }: { source: Source; done: () => void }) {
  const [key, setKey] = useState("");
  const [trouble, setTrouble] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await actions.changeSource(source.id, { key: key.trim() });
      done();
      say(t("settings.key_changed"));
    } catch (error) {
      const code = error instanceof Problem ? error.code : "unknown";
      setTrouble(code === "wrong_key" ? t("add.wrong_key", { name: source.name }) : problem(code));
    }
    setBusy(false);
  };
  return (
    <form
      className="form"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <label className="line">
        <span>{t("add.key")}</span>
        <input
          className="input"
          type="password"
          value={key}
          onChange={(event) => {
            setKey(event.target.value);
            setTrouble("");
          }}
          autoComplete="off"
          spellCheck={false}
          dir="ltr"
          // biome-ignore lint/a11y/noAutofocus: the window was opened to fill this in
          autoFocus
        />
      </label>
      {trouble && (
        <p className="refused" role="alert">
          {trouble}
        </p>
      )}
      <div className="buttons">
        <button type="submit" className="button main" disabled={!key.trim() || busy}>
          {t("settings.change_key")}
        </button>
      </div>
    </form>
  );
}

// --- how they run here

const RESTS = [5, 15, 30, 60, 0] as const;
const ROOMS = [0, 8192, 16384, 32768, 65536, 131072] as const;
const PAGE = 8192 / 25; // tokens

function rest(minutes: Settings["rest_after"]): string {
  if (minutes === 0) return t("settings.rest_never");
  return minutes === 60 ? t("settings.rest_hour") : t("settings.rest_minutes", { count: minutes });
}

/** [now]: what the model that runs was given. */
function room(tokens: Settings["room"], now: number): string {
  if (tokens) return t("settings.room_pages", { count: tokens / PAGE });
  return now ? t("settings.room_auto_now", { count: Math.round(now / PAGE) }) : t("settings.room_auto");
}

function inMemory(local: Local, name: string): string {
  if (local.state === "off") return t("settings.memory_free");
  if (local.state === "starting") return t("settings.memory_starting", { name });
  return t(`settings.memory_${local.on_card || "ready"}` as Word, { name });
}

function ThisComputer() {
  const here = useHere();
  const local = useKnown((known) => known.local);
  const settings = useKnown((known) => known.settings);
  const files = useKnown((known) => known.sources.find((one) => one.id === "here")?.models);
  const computer = useComputer();
  const [choosing, setChoosing] = useState(false);
  const base = useId();
  const nvidia = computer?.cards.some((one) => one.maker === "nvidia");
  const name = files?.find((one) => one.name === local.model)?.label ?? "";
  return (
    <section>
      <h2>{t("settings.computer")}</h2>
      <p className="soft" role="status">
        {inMemory(local, name)}
      </p>
      <div className="setting">
        <label htmlFor={`${base}-pause`}>
          {t("pause.pause")}
          <small>{t("settings.pause_why")}</small>
        </label>
        <Toggle id={`${base}-pause`} on={local.paused} change={(on) => attempt(actions.pauseAI(on))} />
      </div>
      <div className="setting">
        <label htmlFor={`${base}-rest`}>{t("settings.rest")}</label>
        <Choice
          id={`${base}-rest`}
          value={settings.rest_after}
          options={RESTS.map((minutes) => ({ value: minutes, name: rest(minutes) }))}
          change={(rest_after) => attempt(actions.changeSettings({ rest_after }))}
        />
      </div>
      <div className="setting">
        <label htmlFor={`${base}-room`}>
          {t("settings.room")}
          <small>{t("settings.room_why")}</small>
        </label>
        <Choice
          id={`${base}-room`}
          value={settings.room}
          options={ROOMS.map((one) => ({ value: one, name: room(one, settings.room ? 0 : local.limit) }))}
          change={(room) => attempt(actions.changeSettings({ room }))}
        />
      </div>
      <div className="setting">
        <label htmlFor={`${base}-graphics`}>
          {t("settings.graphics")}
          {nvidia && <small>{t("settings.graphics_why")}</small>}
        </label>
        <Choice
          id={`${base}-graphics`}
          value={settings.graphics}
          options={(["auto", "vulkan", "cuda", "cpu"] as const)
            .filter((one) => one !== "cuda" || nvidia || settings.graphics === "cuda")
            .map((one) => ({ value: one, name: t(`settings.graphics_${one}`) }))}
          change={(graphics) => attempt(actions.changeSettings({ graphics }))}
        />
      </div>
      {here && (
        <div className="setting">
          <span>
            {t("settings.folder")}
            <small>
              <bdi>{computer?.folder}</bdi>
            </small>
          </span>
          <button type="button" className="button" onClick={() => setChoosing(true)}>
            {t("settings.folder_change")}
          </button>
        </div>
      )}
      <Sheet open={choosing} close={() => setChoosing(false)} title={t("settings.folder")}>
        <Files
          want="folder"
          pick={async (path) => {
            if (await attempt(actions.changeSettings({ models_folder: path }))) setChoosing(false);
          }}
        />
      </Sheet>
    </section>
  );
}
