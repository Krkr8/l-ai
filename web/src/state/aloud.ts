/** Reading a reply aloud. The engine turns a few sentences at a time into sound, and this plays them. */
import { inPieces, toSay } from "../talk/spoken";
import { ask, askForFile, Problem } from "./api";
import { shared } from "./little";
import { unpacked } from "./sound";
import { get } from "./store";

/** What is being read, by the name that whoever began it gave: the id of a message. "" for nothing. */
export const reading = shared<{ what: string; begun: boolean }>({ what: "", begun: false });

type Player = {
  /** Until it was heard, or until it is stopped. */
  play: (sound: Blob) => Promise<void>;
  stop: () => void;
};

/** The view in the window on Linux often has no way to the loudspeakers, so the engine plays it in its place. */
const throughEngine = () => get().desktop.here && get().desktop.speaker;
export const canPlay = () => throughEngine() || "AudioContext" in window;

let ending: AbortController | null = null;

export function quiet() {
  ending?.abort();
  ending = null;
  reading.set({ what: "", begun: false });
}

/** Begins at once, and stops whatever was read before. Called within a click, or an iPhone stays silent. */
export async function readAloud(what: string, text: string): Promise<void> {
  quiet();
  const pieces = inPieces(toSay(text));
  if (!pieces.length) throw new Problem("voice_nothing");
  const mine = new AbortController();
  ending = mine;
  const { signal } = mine;
  const player = throughEngine() ? engine() : browser();
  const stopped = new Promise<void>((done) => signal.addEventListener("abort", () => done()));
  signal.addEventListener("abort", player.stop);
  reading.set({ what, begun: false });
  const fetched = (piece: string) => {
    const order = { text: piece, around: text.slice(0, 3000), small: Boolean(window.farAway) };
    const sound = askForFile("POST", "/voice", order, { signal });
    sound.catch(() => {}); // it is heard about when its turn comes
    return sound;
  };
  try {
    let next: Promise<Blob> | undefined = fetched(pieces[0] as string);
    for (let at = 1; next; at++) {
      const sound: Blob = await next;
      const piece = pieces[at];
      next = piece === undefined || signal.aborted ? undefined : fetched(piece); // while this one is heard
      if (signal.aborted) return;
      reading.set({ what, begun: true });
      if (sound.size) await Promise.race([player.play(sound), stopped]);
      if (signal.aborted) return;
    }
  } catch (error) {
    if (!signal.aborted) throw error;
  } finally {
    if (ending === mine) quiet();
  }
}

function engine(): Player {
  return {
    play: async (sound) => void (await ask("POST", "/speaker", sound)),
    stop: () => void ask("DELETE", "/speaker").catch(() => {}),
  };
}

function browser(): Player {
  // Without this an iPhone is silent while its switch for the ringer is off.
  const session = (navigator as { audioSession?: { type: string } }).audioSession;
  if (session) session.type = "playback";
  const out = new AudioContext();
  void out.resume();
  let source: AudioBufferSourceNode | undefined;
  return {
    async play(sound) {
      const file = await sound.arrayBuffer();
      let heard: AudioBuffer;
      if (window.farAway) {
        const { samples, rate } = unpacked(file);
        heard = out.createBuffer(1, samples.length, rate);
        heard.copyToChannel(samples, 0);
      } else heard = await out.decodeAudioData(file);
      if (out.state === "closed") return;
      const now = out.createBufferSource();
      source = now;
      now.buffer = heard;
      now.connect(out.destination);
      await new Promise<void>((done) => {
        now.onended = () => done();
        now.start();
      });
    },
    stop() {
      source?.stop();
      if (session) session.type = "auto";
      void out.close();
    },
  };
}
