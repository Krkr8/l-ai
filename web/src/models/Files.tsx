import { ArrowUp, FileBox, Folder as FolderIcon, HardDrive } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Entry, Folder } from "../state/actions";
import * as actions from "../state/actions";
import { Problem } from "../state/api";
import { problem, size, t } from "../words";

/** Looks through the folders of this computer for a model file, or for a place to keep models in. */
export function Files({ want, pick }: { want: "file" | "folder"; pick: (path: string) => void }) {
  const [here, setHere] = useState<Folder>();
  const [text, setText] = useState("");
  const [trouble, setTrouble] = useState("");
  const asked = useRef(0);
  const field = useRef<HTMLInputElement>(null);
  const top = useRef<HTMLDivElement>(null);
  /** Shows a folder. Says what was found, unless it couldn't be read or something else was asked for since. */
  const open = async (path?: string) => {
    const number = ++asked.current; // a slow answer must not push away what was asked for later
    try {
      const found = await actions.folder(path);
      if (number !== asked.current) return;
      setHere(found);
      // Who is already in the field at the beginning is about to type or paste a path of their own.
      if (path !== undefined || document.activeElement !== field.current) setText(found.path);
      setTrouble("");
      return found;
    } catch (error) {
      if (number !== asked.current) return;
      setTrouble(problem(error instanceof Problem ? error.code : "unknown"));
    }
  };
  const typed = text.trim().replace(/^"(.*)"$/, "$1"); // Windows copies paths with quotes
  const elsewhere = !!typed && typed !== here?.path;
  const use = async () => {
    const folder = elsewhere ? await open(typed) : here; // what was typed counts, not what is shown below
    if (folder?.path) pick(folder.path);
  };
  // biome-ignore lint/correctness/useExhaustiveDependencies: only once, at the beginning
  useEffect(() => void open(), []);
  // The next folder begins at its beginning, wherever the one before was scrolled to.
  useEffect(() => {
    if (here && asked.current > 1) top.current?.scrollIntoView({ block: "nearest" });
  }, [here]);
  // The end of a long path says where this is.
  useLayoutEffect(() => {
    const input = field.current;
    if (input && document.activeElement !== input) input.scrollLeft = text ? input.scrollWidth : 0;
  }, [text]);
  return (
    <div className="files">
      {want === "file" && <FoundFiles pick={pick} />}
      <h3>{t(want === "file" ? "files.browse" : "files.browse_folder")}</h3>
      <div className="where" ref={top}>
        <button
          type="button"
          className="icon"
          aria-label={t("files.up")}
          data-tip={t("files.up")}
          disabled={!here || here.parent === null}
          onClick={() => open(here?.parent ?? undefined)}
        >
          <ArrowUp size={17} />
        </button>
        <form
          className="one"
          onSubmit={(event) => {
            event.preventDefault();
            if (want === "file" && /\.gguf$/i.test(typed)) pick(typed);
            else void open(typed);
          }}
        >
          <input
            ref={field}
            value={text}
            dir="ltr"
            aria-label={t("files.path")}
            placeholder={t("files.computer")}
            onChange={(event) => {
              asked.current++;
              setText(event.target.value);
            }}
            autoComplete="off"
            spellCheck={false}
          />
          {want === "file" && (
            <button type="submit" className="button" disabled={!elsewhere}>
              {t("files.open")}
            </button>
          )}
        </form>
        {want === "folder" && (
          <button type="button" className="button main" disabled={!elsewhere && !here?.path} onClick={use}>
            {t("files.use_folder")}
          </button>
        )}
      </div>
      {!!here?.drives.length && (
        <div className="drives">
          {here.drives.map((one) => (
            <button type="button" key={one.path} className="button" onClick={() => open(one.path)}>
              <HardDrive size={15} />
              <bdi>{one.name}</bdi>
            </button>
          ))}
        </div>
      )}
      <ul className="rows">
        {here?.folders.map((one) => (
          <li key={one.path}>
            <button type="button" onClick={() => open(one.path)}>
              <FolderIcon size={17} />
              <bdi className="one">{one.name}</bdi>
            </button>
          </li>
        ))}
        {want === "file" && here?.files.map((one) => <FileRow key={one.path} one={one} pick={pick} />)}
      </ul>
      {here && want === "file" && !here.files.length && <p className="soft">{t("files.empty")}</p>}
      {here && want === "folder" && !here.folders.length && <p className="soft">{t("files.empty_folder")}</p>}
      {trouble && (
        <p className="refused" role="alert">
          {trouble}
        </p>
      )}
    </div>
  );
}

const FileRow = ({ one, pick }: { one: Entry; pick: (path: string) => void }) => (
  <li>
    <button type="button" onClick={() => pick(one.path)} data-tip={one.path}>
      <FileBox size={17} />
      <bdi className="one">{one.name}</bdi>
      {one.size !== undefined && <small>{size(one.size)}</small>}
    </button>
  </li>
);

function FoundFiles({ pick }: { pick: (path: string) => void }) {
  const [found, setFound] = useState<Entry[]>();
  useEffect(() => {
    actions.modelFiles().then(
      ({ files }) => setFound(files),
      () => setFound([]),
    );
  }, []);
  if (found && !found.length) return null;
  return (
    <>
      <h3>{t("files.found")}</h3>
      {found ? (
        <ul className="rows">
          {found.map((one) => (
            <FileRow key={one.path} one={one} pick={pick} />
          ))}
        </ul>
      ) : (
        <p className="soft">{t("files.looking")}</p>
      )}
    </>
  );
}
