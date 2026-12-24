/** Listening to the microphone. Nothing is sent anywhere before the person says that they are done. */
import { ask, askForFile, Problem } from "./api";
import { get } from "./store";

const RATE = 16_000; // what the model for speech was made for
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

const whole = (sample: number) => Math.round(Math.min(1, Math.max(-1, sample)) * 32767);

const TURNS = [-1, -1, -1, -1, 2, 4, 6, 8];
const STEPS = [7];
while (STEPS.length < 89) STEPS.push(Math.min(32767, Math.floor(((STEPS.at(-1) ?? 7) * 11) / 10) + 1));

/**
 * A quarter as large, for the slow way over a relay: for each sample only how far it is from the one before, in steps
 * that grow and shrink with the sound (ADPCM). `unpacked` in `own/speech.py` turns it back.
 */
export function packed(samples: Float32Array): Blob {
  const file = new Uint8Array(8 + Math.ceil(samples.length / 2));
  file.set(new TextEncoder().encode("L-AiADP1"));
  let last = 0;
  let at = 0;
  samples.forEach((one, place) => {
    const step = STEPS[at] ?? 7;
    const away = whole(one) - last;
    const far = Math.min(7, Math.floor((Math.abs(away) * 4) / step));
    const moved = Math.floor(((2 * far + 1) * step) / 8);
    last = Math.min(32767, Math.max(-32768, last + (away < 0 ? -moved : moved)));
    at = Math.min(88, Math.max(0, at + (TURNS[far] ?? 0)));
    const four = far | (away < 0 ? 8 : 0);
    file[8 + (place >> 1)] = (file[8 + (place >> 1)] ?? 0) | (place % 2 ? four << 4 : four);
  });
  return new Blob([file], { type: "application/octet-stream" });
}

export function asWave(samples: Float32Array): Blob {
  const file = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const name = (at: number, letters: string) => {
    for (let one = 0; one < 4; one++) file.setUint8(at + one, letters.charCodeAt(one));
  };
  name(0, "RIFF");
  file.setUint32(4, 36 + samples.length * 2, true);
  name(8, "WAVE");
  name(12, "fmt ");
  file.setUint32(16, 16, true);
  file.setUint16(20, 1, true); // plain samples
  file.setUint16(22, 1, true); // one channel
  file.setUint32(24, RATE, true);
  file.setUint32(28, RATE * 2, true);
  file.setUint16(32, 2, true);
  file.setUint16(34, 16, true);
  name(36, "data");
  file.setUint32(40, samples.length * 2, true);
  samples.forEach((one, at) => {
    file.setInt16(44 + at * 2, whole(one), true);
  });
  return new Blob([file], { type: "audio/wav" });
}
