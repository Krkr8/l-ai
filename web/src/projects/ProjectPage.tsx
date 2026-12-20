import { ChevronDown, ChevronRight } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Toggle } from "../models/Picker";
import { Doing, goTo, Name, ProjectMenu, titleOf } from "../side/Sidebar";
import * as actions from "../state/actions";
import { attempt, renaming } from "../state/page";
import { useKnown } from "../state/store";
import type { Project } from "../state/types";
import { Top } from "../Top";
import { Box } from "../talk/Box";
import { t, when } from "../words";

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
  const chats = useMemo(() => all.filter((chat) => chat.project === project.id), [all, project.id]);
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
