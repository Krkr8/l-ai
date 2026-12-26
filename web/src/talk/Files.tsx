import { CircleAlert, FileText, X } from "lucide-react";
import { Dialog } from "radix-ui";
import { type Attached, drop, useAttached } from "../state/attached";
import { useChosen } from "../state/models";
import type { FileBrief } from "../state/types";
import { useAddress } from "../state/way";
import { problem, size, t } from "../words";

/** What is worth knowing about a file, in a few words. */
function about(file: FileBrief): string {
  if (file.kind !== "pdf" || !file.pages) return size(file.size);
  return file.pages === 1 ? t("attach.page") : t("attach.pages", { count: file.pages });
}

/** The files of the next message. */
export function Chips({ place }: { place: string }) {
  const files = useAttached(place);
  if (!files.length) return null;
  return (
    <ul className="chips" aria-label={t("attach.label")}>
      {files.map((one) => (
        <Chip key={one.key} one={one} remove={() => drop(place, one.key)} />
      ))}
    </ul>
  );
}

export function Chip({ one, remove }: { one: Attached; remove: () => void }) {
  const { file } = one;
  return (
    <li className="chip" data-busy={(!file && !one.problem) || undefined} data-problem={one.problem}>
      {file?.kind === "image" ? (
        <Small id={file.id} />
      ) : one.problem ? (
        <CircleAlert size={18} />
      ) : (
        <FileText size={18} />
      )}
      <span className="two">
        <bdi className="one">{one.name}</bdi>
        <small>{one.problem ? problem(one.problem) : file ? about(file) : t("attach.reading")}</small>
      </span>
      <button
        type="button"
        className="icon"
        onClick={remove}
        aria-label={t("attach.remove", { name: one.name })}
      >
        <X size={15} />
      </button>
    </li>
  );
}

const Small = ({ id }: { id: string }) => <img src={useAddress(`/api/files/${id}`)} alt="" />;

/** Says before sending that the chosen model won't see a picture. */
export function Blind({
  place,
  chat,
  project,
}: {
  place: string;
  chat: string | null;
  project: string | null;
}) {
  const files = useAttached(place);
  const { choice } = useChosen(chat, project);
  const pictures = files.some((one) => one.file?.kind === "image");
  const scans = files.some((one) => one.file?.scans);
  if (!choice || choice.model.sees || !(pictures || scans)) return null;
  return (
    <p className="refused" role="status">
      {t(pictures ? "attach.blind" : "attach.blind_scan", { name: choice.model.label })}
    </p>
  );
}

/** The files that went along with a message. */
export const Sent = ({ files }: { files: FileBrief[] }) => (
  <ul className="sent" aria-label={t("attach.label")}>
    {files.map((file) => (
      <li key={file.id} data-kind={file.kind}>
        {file.kind === "image" ? (
          <Picture file={file} />
        ) : (
          <span className="chip">
            <FileText size={18} />
            <span className="two">
              <bdi className="one">{file.name}</bdi>
              <small>{about(file)}</small>
            </span>
          </span>
        )}
      </li>
    ))}
  </ul>
);

const TALL = 220; // pixels

/** Its place is kept before it is loaded, so that nothing moves. */
function Picture({ file }: { file: FileBrief }) {
  const { width = 4, height = 3 } = file;
  const scale = Math.min(1, TALL / height, 320 / width);
  const address = useAddress(`/api/files/${file.id}`);
  return (
    <Dialog.Root>
      <Dialog.Trigger className="picture" aria-label={t("attach.open", { name: file.name })}>
        <img
          src={address}
          alt={file.name}
          style={{ width: Math.max(48, width * scale), aspectRatio: `${width} / ${height}` }}
        />
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="shade dark" />
        <Dialog.Content className="large-picture" aria-describedby={undefined}>
          <Dialog.Title className="hidden">{file.name}</Dialog.Title>
          <Dialog.Close className="large-close" aria-label={t("add.close")}>
            <img src={address} alt={file.name} />
          </Dialog.Close>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
