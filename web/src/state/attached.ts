/** The files that will go along with the next message of each chat, and those on their way into a project. */
import * as actions from "./actions";
import { Problem, randomKey } from "./api";
import { shared } from "./little";
import type { FileBrief } from "./types";
import { known } from "./way";

export type Attached = {
  key: string;
  name: string;
  size: number;
  /** Missing as long as it is being read. */
  file?: FileBrief;
  problem?: string;
};

export const MOST = 20;
export const attached = shared<Record<string, Attached[]>>({});
const reading = new Map<string, Promise<void>>();
const none: Attached[] = [];

export const at = (place: string) => attached.get()[place] ?? none;
export const useAttached = (place: string) => attached.use()[place] ?? none;

export function put(place: string, files: Attached[]) {
  const { [place]: _, ...others } = attached.get();
  attached.set(files.length ? { ...others, [place]: files } : others);
}

/** [keep]: what is done with each file after it was read. Then it belongs somewhere else. */
export function attach(place: string, files: File[], keep?: (file: FileBrief) => Promise<unknown>): void {
  for (const file of files) {
    const key = randomKey();
    const name = file.name || "file";
    const one: Attached = { key, name, size: file.size };
    if (at(place).length >= MOST) return;
    put(place, [...at(place), one]);
    const done = (changes: Partial<Attached>) =>
      attached.set(
        Object.fromEntries(
          Object.entries(attached.get()).map(([where, all]) => [
            where,
            all.map((other) => (other.key === key ? { ...other, ...changes } : other)),
          ]),
        ),
      );
    const read = async () => {
      try {
        const ready = await fitting(file);
        const kept = await actions.addUpload(ready.name, ready.content);
        if (kept.kind === "image") known(`/api/files/${kept.id}`, ready.content);
        done({ file: kept }); // before it is kept: the news of that can be here sooner than the answer
        if (keep) {
          await keep(kept);
          setTimeout(() => drop(place, key), 1000); // by then it is shown where it belongs now
        }
      } catch (error) {
        done({ problem: error instanceof Problem ? error.code : "unknown" });
      }
      reading.delete(key);
    };
    reading.set(key, read());
  }
}

export const drop = (place: string, key: string) =>
  put(
    place,
    at(place).filter((one) => one.key !== key),
  );

/** Waits until everything was read. */
export const settled = (place: string) => Promise.all(at(place).map((one) => reading.get(one.key)));

const LONGEST_SIDE = 1600; // pixels: models look at no more than that
const SMALL = 3_000_000; // bytes
const SMALL_FAR = 150_000; // the free relays let 46 kB through in a second

/**
 * Photos are made smaller, and become a kind that every model knows. Where and when a photo was taken stands in the
 * file too; drawing it anew leaves that behind.
 */
async function fitting(file: File): Promise<{ name: string; content: Blob }> {
  const picture =
    file.type.startsWith("image/") || /\.(heic|heif|avif|webp|jpe?g|png|gif|bmp)$/i.test(file.name);
  if (!picture || file.type === "image/svg+xml") return { name: file.name || "file", content: file };
  let bitmap: ImageBitmap;
  try {
    bitmap = await createImageBitmap(file);
  } catch {
    throw new Problem("picture_broken");
  }
  const scale = Math.min(1, LONGEST_SIDE / Math.max(bitmap.width, bitmap.height));
  const png = file.type === "image/png";
  const small = window.farAway ? SMALL_FAR : SMALL;
  if (png && scale === 1 && file.size < small) {
    bitmap.close();
    return { name: file.name, content: file };
  }
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const brush = canvas.getContext("2d");
  if (!brush) throw new Problem("picture_broken");
  brush.imageSmoothingQuality = "high";
  brush.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  const draw = (type: string) =>
    new Promise<Blob | null>((done) => canvas.toBlob(done, type, window.farAway ? 0.7 : 0.9));
  let content = png ? await draw("image/png") : null;
  if (!content || content.size > small) {
    brush.globalCompositeOperation = "destination-over";
    brush.fillStyle = "#fff"; // JPEG has no clear parts
    brush.fillRect(0, 0, canvas.width, canvas.height);
    content = await draw("image/jpeg");
  }
  if (!content) throw new Problem("picture_broken");
  return { name: file.name, content };
}

/** The pictures that were copied somewhere, for a paste that says nothing about them. */
export async function copiedPictures(): Promise<File[]> {
  const found: File[] = [];
  for (const item of (await navigator.clipboard?.read?.().catch(() => [])) ?? []) {
    const type = item.types.find((one) => /^image\/(png|jpeg|webp|gif|bmp)$/.test(one));
    if (type) found.push(new File([await item.getType(type)], `picture.${type.slice(6)}`, { type }));
  }
  return found;
}
