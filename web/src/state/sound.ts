/** Sound on its way to the engine and back: as a plain file, or a quarter as large for the slow way over a relay. */

export const RATE = 16_000; // what the model for speech was made for
/** Of what is read aloud on a slow way. The engine counts on it too. */
const SMALL_RATE = 22_050;

const whole = (sample: number) => Math.round(Math.min(1, Math.max(-1, sample)) * 32767);

const HEAD = 8; // letters that say what it is
const TURNS = [-1, -1, -1, -1, 2, 4, 6, 8];
const STEPS = [7];
while (STEPS.length < 89) STEPS.push(Math.min(32767, Math.floor(((STEPS.at(-1) ?? 7) * 11) / 10) + 1));

/** How far the next sample is from the last one, and which step comes then. */
function moved(four: number, last: number, at: number): [number, number] {
  const far = four & 7;
  const by = Math.floor(((2 * far + 1) * (STEPS[at] ?? 7)) / 8);
  return [
    Math.min(32767, Math.max(-32768, last + (four & 8 ? -by : by))),
    Math.min(88, Math.max(0, at + (TURNS[far] ?? 0))),
  ];
}

/**
 * For each sample only how far it is from the one before, in steps that grow and shrink with the sound (ADPCM).
 * `own/sound.py` has the same two.
 */
export function packed(samples: Float32Array): Blob {
  const file = new Uint8Array(HEAD + Math.ceil(samples.length / 2));
  file.set(new TextEncoder().encode("L-AiADP1"));
  let last = 0;
  let at = 0;
  samples.forEach((one, place) => {
    const away = whole(one) - last;
    const far = Math.min(7, Math.floor((Math.abs(away) * 4) / (STEPS[at] ?? 7)));
    const four = far | (away < 0 ? 8 : 0);
    [last, at] = moved(four, last, at);
    const two = HEAD + (place >> 1);
    file[two] = (file[two] ?? 0) | (place % 2 ? four << 4 : four);
  });
  return new Blob([file], { type: "application/octet-stream" });
}

export function unpacked(file: ArrayBuffer): { samples: Float32Array<ArrayBuffer>; rate: number } {
  const small = new Uint8Array(file, HEAD);
  const samples = new Float32Array(small.length * 2);
  let last = 0;
  let at = 0;
  for (let place = 0; place < samples.length; place++) {
    const two = small[place >> 1] ?? 0;
    [last, at] = moved(place % 2 ? two >> 4 : two & 15, last, at);
    samples[place] = last / 32768;
  }
  return { samples, rate: SMALL_RATE };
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
