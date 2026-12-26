/** Listening to the microphone. Nothing is sent anywhere before the person says that they are done. */
import { ask, askForFile, Problem } from "./api";
import { asWave, packed, RATE } from "./sound";
import { get } from "./store";

/** Seconds in one recording. The engine takes no more. */
export const LONGEST = 295;

export type Listening = {
  /** How loud it is right now, between 0 and 1. */
  level: () => number;
  /** Ends it, and gives back what was heard. */
  done: () => Promise<Blob>;
  /** Ends it, and forgets what was heard. */
  drop: () => void;
};

/** The window on Linux has no microphone, so the engine listens in its place. */
const throughEngine = () => get().desktop.here && get().desktop.microphone;
export const canListen = () => throughEngine() || Boolean(navigator.mediaDevices?.getUserMedia);

export const listen = () => (throughEngine() ? askEngine() : askBrowser());

/** Whispering is seen too: ears don't count like microphones do. */
const seen = (loud: number) => Math.min(1, Math.max(0, (20 * Math.log10(loud + 1e-6) + 64) / 50));

async function askEngine(): Promise<Listening> {
  await ask("POST", "/microphone", { on: true });
  let level = 0;
  let open = true;
  void (async () => {
    while (open) {
      const now = await ask<{ level: number }>("GET", "/microphone").catch(() => ({ level: 0 }));
      level = seen(now.level);
      await new Promise((done) => setTimeout(done, 70));
    }
  })();
  const stop = () => {
    open = false;
    return askForFile("POST", "/microphone", { on: false });
  };
  return { level: () => level, done: stop, drop: () => void stop().catch(() => {}) };
}

async function askBrowser(): Promise<Listening> {
  let sound: MediaStream;
  try {
    sound = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } });
  } catch (error) {
    const refused = error instanceof DOMException && error.name === "NotAllowedError";
    throw new Problem(refused ? "microphone_refused" : "no_microphone");
  }
  const recorder = new MediaRecorder(sound);
  const parts: Blob[] = [];
  recorder.ondataavailable = (event) => parts.push(event.data);
  const ears = new AudioContext();
  const meter = ears.createAnalyser();
  meter.fftSize = 1024;
  ears.createMediaStreamSource(sound).connect(meter);
  const samples = new Float32Array(meter.fftSize);
  const ended = new Promise<void>((done) => recorder.addEventListener("stop", () => done(), { once: true }));
  recorder.start();
  const stop = () => {
    if (recorder.state !== "inactive") recorder.stop();
    for (const track of sound.getTracks()) track.stop();
    void ears.close();
  };
  return {
    level: () => {
      meter.getFloatTimeDomainData(samples);
      return seen(Math.sqrt(samples.reduce((sum, one) => sum + one * one, 0) / samples.length));
    },
    done: async () => {
      stop();
      await ended;
      return plain(new Blob(parts, { type: recorder.mimeType }));
    },
    drop: stop,
  };
}

/** Every browser records in another way. The engine gets the same simple kind of file from all of them. */
async function plain(recording: Blob): Promise<Blob> {
  let samples = new Float32Array(); // it may end before there is anything in it
  try {
    const reader = new OfflineAudioContext(1, 1, RATE);
    samples = (await reader.decodeAudioData(await recording.arrayBuffer())).getChannelData(0);
  } catch {}
  return window.farAway ? packed(samples) : asWave(samples);
}
