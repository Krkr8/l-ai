import { ArrowUp, FileBox, Folder as FolderIcon } from "lucide-react";
import { useEffect, useState } from "react";
import type { Entry, Folder } from "../state/actions";
import * as actions from "../state/actions";
import { Problem } from "../state/api";
import { problem, size, t } from "../words";

/** Looks through the folders of this computer for a model file, or for a place to keep models in. */
export function Files({ want, pick }: { want: "file" | "folder"; pick: (path: string) => void }) {
  const [here, setHere] = useState<Folder>();
  const [trouble, setTrouble] = useState("");
  const open = async (path?: string) => {
    try {
      setHere(await actions.folder(path));
      setTrouble("");
    } catch (error) {
      setTrouble(problem(error instanceof Problem ? error.code : "unknown"));
    }
  };
  // biome-ignore lint/correctness/useExhaustiveDependencies: only once, at the beginning
  useEffect(() => void open(), []);
  return (
    <div className="files">
      {want === "file" && <FoundFiles pick={pick} />}
      <h3>{t(want === "file" ? "files.browse" : "files.browse_folder")}</h3>
      <div className="where">
        <button
          type="button"
          className="icon"
          aria-label={t("files.up")}
          title={t("files.up")}
          disabled={!here || here.parent === null}
          onClick={() => open(here?.parent ?? undefined)}
        >
          <ArrowUp size={17} />
        </button>
        <bdi className="one" title={here?.path}>
          {here?.path || t("files.computer")}
        </bdi>
        {want === "folder" && (
          <button
            type="button"
            className="button main"
            disabled={!here?.path}
            onClick={() => here && pick(here.path)}
          >
            {t("files.use_folder")}
          </button>
        )}
      </div>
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
    <button type="button" onClick={() => pick(one.path)} title={one.path}>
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
