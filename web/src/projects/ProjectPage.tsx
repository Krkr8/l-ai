import { ChevronDown, ChevronRight, Plus } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Toggle } from "../models/Picker";
import { Doing, goTo, Name, ProjectMenu, titleOf } from "../side/Sidebar";
import * as actions from "../state/actions";
import { attach, drop, MOST, useAttached } from "../state/attached";
import { attempt, renaming, say } from "../state/page";
import { useKnown } from "../state/store";
import type { FileBrief, Project } from "../state/types";
import { Top } from "../Top";
import { Box } from "../talk/Box";
import { Chip } from "../talk/Files";
import { problem, t, when } from "../words";

export function ProjectPage({ id }: { id: string }) {
  const project = useKnown((known) => known.projects.find((one) => one.id === id));
  const loaded = useKnown((known) => known.loaded);
  return (
    <main className="talk" id="talk">
      <Top />
      {project ? (
        <Shown key={project.id} project={project} />
      ) : (
        <div className="conversation empty">{loaded && <p className="aside">{t("project.gone")}</p>}</div>
      )}
    </main>
  );
}

function Shown({ project }: { project: Project }) {
  const all = useKnown((known) => known.chats);
  const chats = useMemo(
    () => all.filter((chat) => chat.project === project.id && !chat.archived),
    [all, project.id],
  );
  const [menu, setMenu] = useState(false);
  const naming = renaming.use() === `top ${project.id}`;
  return (
    <div className="project">
      <div className="column">
        {naming ? (
          <Name
            id={project.id}
            at="top"
            value={project.name}
            label={t("project.name")}
            save={(name) => actions.changeProject(project.id, { name })}
          />
        ) : (
          <h1>
            <ProjectMenu project={project} at="top" open={menu} setOpen={setMenu}>
              <button type="button" className="title">
                <span className="one" dir="auto">
                  {project.name}
                </span>
                <ChevronDown size={18} />
              </button>
            </ProjectMenu>
          </h1>
        )}
        <Instructions project={project} />
        <Files project={project} />
        <Chosen project={project} />
        <Box chat={null} project={project.id} writing={false} sent={goTo} />
        <section>
          <h2>{t("side.chats")}</h2>
          {chats.length ? (
            <ul className="rows">
              {chats.map((chat) => (
                <li key={chat.id}>
                  <button type="button" onClick={() => goTo(chat.id)}>
                    <span className="one" dir="auto">
                      {titleOf(chat)}
                    </span>
                    <Doing chat={chat} />
                    <small>{when(chat.updated)}</small>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="aside">{t("project.no_chats")}</p>
          )}
        </section>
      </div>
    </div>
  );
}

/** What every chat in it knows. */
function Files({ project }: { project: Project }) {
  const place = `files of ${project.id}`;
  const coming = useAttached(place).filter((one) => !project.files.some((file) => file.id === one.file?.id));
  const picking = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const base = useId();
  const add = (files: FileList | null) => {
    if (project.files.length + coming.length + (files?.length ?? 0) > MOST) say(problem("too_many_files"));
    attach(place, [...(files ?? [])], (file) => actions.addProjectFile(project.id, file.id));
  };
  const remove = async (file: FileBrief) => {
    if (await attempt(actions.removeProjectFile(project.id, file.id)))
      say(t("project.file_removed", { name: file.name }), () =>
        attempt(actions.addProjectFile(project.id, file.id)),
      );
  };
  return (
    // What is dropped anywhere else goes along with the next message.
    <section
      className="project-files"
      aria-labelledby={base}
      data-dropping={over || undefined}
      onDragOver={(event) => {
        if (!event.dataTransfer.types.includes("Files")) return;
        event.preventDefault();
        event.stopPropagation();
        setOver(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false);
      }}
      onDrop={(event) => {
        setOver(false);
        if (!event.dataTransfer.files.length) return;
        event.preventDefault();
        event.stopPropagation();
        add(event.dataTransfer.files);
      }}
    >
      <header>
        <h2 id={base}>{t("project.files")}</h2>
        <button type="button" className="quiet" onClick={() => picking.current?.click()}>
          <Plus size={15} />
          {t("project.files_add")}
        </button>
      </header>
      <input
        ref={picking}
        type="file"
        multiple
        hidden
        onChange={(event) => {
          add(event.target.files);
          event.target.value = ""; // so that the same file can be chosen again
        }}
      />
      {project.files.length + coming.length > 0 && (
        <ul className="chips" aria-labelledby={base}>
          {project.files.map((file) => (
            <Chip key={file.id} one={{ ...file, key: file.id, file }} remove={() => void remove(file)} />
          ))}
          {coming.map((one) => (
            <Chip key={one.file?.id ?? one.key} one={one} remove={() => drop(place, one.key)} />
          ))}
        </ul>
      )}
      <p className="soft">{t("project.files_why")}</p>
    </section>
  );
}

/** Which connectors its chats may use. As long as nobody chose, that is all of them, also those added later. */
function Chosen({ project }: { project: Project }) {
  const connectors = useKnown((known) => known.connectors);
  const base = useId();
  if (!connectors.length) return null;
  const all = connectors.map((one) => one.id);
  const now = project.connectors ?? all;
  const change = (id: string, on: boolean) => {
    const next = all.filter((one) => (one === id ? on : now.includes(one)));
    const changes = { connectors: next.length === all.length ? null : next };
    void attempt(actions.changeProject(project.id, changes));
  };
  const count = now.filter((one) => all.includes(one)).length;
  return (
    <details className="advanced chosen">
      <summary>
        <ChevronRight size={15} className="turns" />
        {t("project.connectors")}
        <small>
          {count === all.length
            ? t("project.connectors_all")
            : t("project.connectors_some", { count, all: all.length })}
        </small>
      </summary>
      <p className="soft">{t("project.connectors_why")}</p>
      {connectors.map((one) => (
        <div key={one.id} className="setting">
          <label htmlFor={`${base}-${one.id}`} dir="auto">
            {one.name}
          </label>
          <Toggle id={`${base}-${one.id}`} on={now.includes(one.id)} change={(on) => change(one.id, on)} />
        </div>
      ))}
    </details>
  );
}

/** Saved by itself, a moment after the last letter. */
function Instructions({ project }: { project: Project }) {
  const [text, setText] = useState(project.instructions);
  const [state, setState] = useState<"" | "saving" | "saved">("");
  const latest = useRef({ text, saved: project.instructions });
  latest.current.text = text;
  useEffect(() => {
    // Changed on another device, and not here.
    if (latest.current.text === latest.current.saved) setText(project.instructions);
    latest.current.saved = project.instructions;
  }, [project.instructions]);
  const save = useRef(async () => {
    const { text, saved } = latest.current;
    if (text === saved) return;
    latest.current.saved = text;
    if (await attempt(actions.changeProject(project.id, { instructions: text }))) setState("saved");
    else latest.current.saved = saved;
  });
  useEffect(() => {
    if (text === latest.current.saved) return;
    setState("saving");
    const timer = setTimeout(() => save.current(), 600);
    return () => clearTimeout(timer);
  }, [text]);
  useEffect(() => {
    const leave = () => void save.current();
    return leave;
  }, []);
  return (
    <label className="instructions">
      <span>
        {t("project.instructions")}
        <small role="status">
          {state && t(state === "saved" && text === project.instructions ? "main.saved" : "main.saving")}
        </small>
      </span>
      <div className="grow" data-value={text.slice(0, 4000)}>
        <textarea
          value={text}
          onChange={(event) => setText(event.target.value)}
          onBlur={() => void save.current()}
          placeholder={t("project.instructions_hint")}
          rows={1}
          dir="auto"
        />
      </div>
    </label>
  );
}
